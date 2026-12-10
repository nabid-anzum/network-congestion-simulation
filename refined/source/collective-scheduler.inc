
// MSC supplemental communication-only ring collective scheduler.
// A group releases its next phase only after every transfer in
// the active phase has completed. Different groups are independent.

struct MscGroup {
    uint64_t firstRelease;
    uint32_t phase;
    bool active;
    bool finished;
    std::map<uint32_t, std::vector<FlowInput> > phases;
    std::set<uint32_t> outstanding;

    MscGroup() :
        firstRelease(0),
        phase(0),
        active(false),
        finished(false) {}
};

struct MscTransfer {
    uint32_t group;
    uint32_t phase;
    uint32_t src;
    uint32_t dst;
    uint32_t size;
};

static bool mscEnabled = false;
static std::map<uint32_t, MscGroup> mscGroups;
static std::map<uint32_t, MscTransfer> mscTransfers;
static std::ofstream mscEvents;

static void MscRequire(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "MSC VALIDATION ERROR: "
                  << message << std::endl;
        std::abort();
    }
}

static void MscLog(
    uint32_t group, uint32_t phase,
    const char* event, uint32_t dport
) {
    mscEvents << group << "," << phase << ","
              << event << "," << dport << ","
              << Simulator::Now().GetTimeStep()
              << "\n";
    mscEvents.flush();
}

static void MscLaunchPhase(uint32_t groupId) {
    MscGroup& group = mscGroups.at(groupId);

    MscRequire(!group.active, "Phase already active");
    MscRequire(!group.finished, "Group already finished");
    MscRequire(group.outstanding.empty(), "Pending transfers");

    const std::vector<FlowInput>& flows =
        group.phases.at(group.phase);

    MscRequire(flows.size() == 8, "Incorrect rank count");

    group.active = true;

    MscLog(groupId, group.phase, "release", 0);

    for (const FlowInput& f : flows) {
        MscRequire(
            group.outstanding.insert(f.dport).second,
            "Duplicate outstanding transfer"
        );

        uint32_t sourcePort =
            portNumder[f.src][f.dst]++;

        uint64_t window = has_win
            ? (global_t == 1
                ? maxBdp
                : pairBdp[n.Get(f.src)][n.Get(f.dst)])
            : 0;

        uint64_t rtt = global_t == 1
            ? maxRtt
            : pairRtt[f.src][f.dst];

        RdmaClientHelper helper(
            f.pg,
            serverAddress[f.src],
            serverAddress[f.dst],
            sourcePort,
            f.dport,
            f.maxPacketCount,
            window,
            rtt
        );

        ApplicationContainer app =
            helper.Install(n.Get(f.src));

        app.Start(Time(0));
    }
}

static void MscComplete(
    uint32_t dport, uint32_t src,
    uint32_t dst, uint64_t size
) {
    if (!mscEnabled)
        return;

    MscRequire(
        mscTransfers.count(dport) == 1,
        "Unknown completed transfer"
    );

    const MscTransfer& transfer =
        mscTransfers.at(dport);

    MscGroup& group =
        mscGroups.at(transfer.group);

    MscRequire(group.active, "Inactive group completion");
    MscRequire(
        group.phase == transfer.phase,
        "Completion from incorrect phase"
    );

    MscRequire(
        src == transfer.src &&
        dst == transfer.dst &&
        size == transfer.size,
        "Transfer identity mismatch"
    );

    MscRequire(
        group.outstanding.erase(dport) == 1,
        "Duplicate completion"
    );

    MscLog(
        transfer.group, group.phase,
        "flow_done", dport
    );

    if (!group.outstanding.empty())
        return;

    group.active = false;

    MscLog(
        transfer.group, group.phase,
        "phase_done", 0
    );

    if (group.phase + 1 == group.phases.size()) {
        group.finished = true;

        MscLog(
            transfer.group, group.phase,
            "collective_done", 0
        );
    } else {
        ++group.phase;

        // Defer until the original RDMA callback has returned
        // and the completed queue pair has been cleaned up.
        Simulator::Schedule(
            NanoSeconds(1),
            &MscLaunchPhase,
            transfer.group
        );
    }
}

static void MscInitialize(
    const char* planPath,
    const char* eventPath
) {
    MscRequire(
        flow_num == 0,
        "Collective mode requires empty ordinary flow input"
    );

    std::ifstream plan(planPath);

    MscRequire(plan.good(), "Cannot open collective plan");

    uint32_t count = 0;
    plan >> count;

    MscRequire(
        plan.good() && count > 0 && count <= 60000,
        "Invalid collective transfer count"
    );

    for (uint32_t i = 0; i < count; ++i) {
        uint32_t groupId, phase;
        uint64_t firstRelease;
        FlowInput f = {0};

        plan >> groupId >> phase
             >> f.src >> f.dst >> f.pg >> f.dport
             >> f.maxPacketCount >> firstRelease;

        MscRequire(!plan.fail(), "Invalid plan row");

        MscRequire(
            phase < 14 &&
            f.src < n.GetN() &&
            f.dst < n.GetN() &&
            f.src != f.dst &&
            f.dport > 0 &&
            f.dport < 65536 &&
            f.maxPacketCount > 0,
            "Invalid transfer fields"
        );

        MscRequire(
            n.Get(f.src)->GetNodeType() == 0 &&
            n.Get(f.dst)->GetNodeType() == 0,
            "Transfer endpoint is not a host"
        );

        MscRequire(
            pairBw[f.src][f.dst] > 0,
            "Unreachable destination"
        );

        MscGroup& group = mscGroups[groupId];

        if (group.phases.empty())
            group.firstRelease = firstRelease;

        MscRequire(
            group.firstRelease == firstRelease,
            "Inconsistent group release time"
        );

        group.phases[phase].push_back(f);

        MscTransfer transfer = {
            groupId, phase, f.src,
            f.dst, f.maxPacketCount
        };

        MscRequire(
            mscTransfers.insert(
                std::make_pair(f.dport, transfer)
            ).second,
            "Duplicate plan destination port"
        );
    }

    std::string extra;

    MscRequire(
        !(plan >> extra),
        "Unexpected trailing plan data"
    );

    mscEvents.open(eventPath);

    MscRequire(
        mscEvents.good(),
        "Cannot create collective event log"
    );

    mscEvents
        << "group,phase,event,dport,time_ns\n";

    mscEnabled = true;

    for (auto& entry : mscGroups) {
        MscGroup& group = entry.second;

        MscRequire(
            group.phases.size() == 14,
            "Expected 14 collective phases"
        );

        for (uint32_t phase = 0; phase < 14; ++phase) {
            MscRequire(
                group.phases.count(phase) == 1 &&
                group.phases.at(phase).size() == 8,
                "Invalid phase plan"
            );
        }

        Simulator::Schedule(
            NanoSeconds(group.firstRelease),
            &MscLaunchPhase,
            entry.first
        );
    }

    std::cout
        << "MSC collective scheduler enabled: "
        << mscGroups.size() << " groups, "
        << mscTransfers.size() << " transfers\n";
}

static void MscFinalize() {
    if (!mscEnabled)
        return;

    for (const auto& entry : mscGroups) {
        MscRequire(
            entry.second.finished &&
            !entry.second.active &&
            entry.second.outstanding.empty(),
            "Collective unfinished at simulation stop"
        );
    }

    mscEvents.close();

    std::cout
        << "MSC ALL COLLECTIVES COMPLETED\n";
}

