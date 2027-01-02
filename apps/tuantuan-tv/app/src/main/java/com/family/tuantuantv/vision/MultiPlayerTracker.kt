package com.family.tuantuantv.vision

import kotlin.math.abs
import kotlin.math.hypot

enum class PlayerSelectMode(val label: String) {
    LOCK_ONE("锁定单人"),
    LOCK_TWO("双人同玩"),
    ALL_PLAYERS("全员同玩");

    fun next(): PlayerSelectMode = when (this) {
        LOCK_ONE -> LOCK_TWO
        LOCK_TWO -> ALL_PLAYERS
        ALL_PLAYERS -> LOCK_ONE
    }
}

data class TrackedPerson(
    val trackId: Int,
    val displayNumber: Int,
    val landmarks: List<NormPoint>,
    val centerX: Float,
    val centerY: Float,
    val headX: Float,
    val headY: Float,
    val shoulderY: Float,
    val shoulderWidth: Float,
    val earWidth: Float,
    val reachTopY: Float,
    val reachBottomY: Float,
    val motionEnergy: Float,
    val isActive: Boolean,
    val isPrimary: Boolean,
    /** 0=玩家1(金), 1=玩家2(珊瑚粉), 2=玩家3(天蓝), -1=旁观 */
    val colorSlot: Int,
    val raisingHand: Boolean,
    val claimProgress: Float
) {
    fun toTrackedPlayer(): TrackedPlayer = TrackedPlayer(
        poseIndex = trackId,
        landmarks = landmarks,
        centerX = centerX,
        headX = headX,
        headY = headY,
        shoulderY = shoulderY,
        shoulderWidth = shoulderWidth,
        earWidth = earWidth,
        reachTopY = reachTopY,
        reachBottomY = reachBottomY
    )
}

/**
 * V32.0 客厅多人持久化身份追踪器 & 儿童防跳人锁定引擎：
 * - 为画面中每个人分配持久化 trackId（按躯干中心 + 肩宽 + 头高综合代价匹配），彻底解决 MediaPipe 多人顺序互换与大人横穿串台；
 * - 新增 LockedProfile 6 秒外貌重连记忆 + 主角 2.6 秒丢失宽限期：宝宝转身/蹲下/被大人遮挡 1~5 秒后再回来，无缝重锁回宝宝，绝不跳去锁定旁边的成年人；
 * - 移除大人肩宽偏置（sizeScore），改为儿童比例/活跃度优先；
 * - 3 岁短臂友好举手判定（过肩或近鼻）+ 丢帧漏桶容错（单帧掉点不归零），缩短报到时长至 500ms。
 */
class MultiPlayerTracker(
    private val matchMaxDistance: Float = 0.34f,
    private val gracePeriodMs: Long = 2600L,
    private val bystanderGraceMs: Long = 950L,
    private val reacquireMemoryMs: Long = 6000L,
    private val handClaimMs: Long = 500L,
    private val claimSwitchMs: Long = 1300L,
    private val lobbyActiveWaveMs: Long = 900L
) {
    private data class RawCandidate(
        val landmarks: List<NormPoint>,
        val centerX: Float,
        val centerY: Float,
        val headX: Float,
        val headY: Float,
        val shoulderY: Float,
        val shoulderWidth: Float,
        val bothShouldersVis: Boolean,
        val earWidth: Float,
        val raisingHand: Boolean
    )

    private data class LockedProfile(
        val trackId: Int,
        val colorSlot: Int,
        val shoulderWidth: Float,
        val headY: Float,
        val centerX: Float,
        val centerY: Float,
        val lastSeenMs: Long
    )

    private class TrackState(
        val trackId: Int,
        var centerX: Float,
        var centerY: Float,
        var headY: Float,
        var shoulderWidth: Float,
        var lastSeenMs: Long,
        val smoother: PoseSmoothingFilter = PoseSmoothingFilter(alpha = 0.44f, maxJumpDelta = 0.28f),
        var prevMotionPts: List<NormPoint>? = null,
        var handRaiseAccumMs: Long = 0L,
        var handRaiseActive: Boolean = false,
        var activeCenterAccumMs: Long = 0L,
        var lastUpdateMs: Long = -1L,
        var lastPerson: TrackedPerson? = null
    )

    var mode: PlayerSelectMode = PlayerSelectMode.LOCK_ONE
        private set

    /** 当开启“举手选人”时，任意人举手满 0.5s（若接管已锁定主角则需 1.3s）即可接管 */
    var handClaimEnabled: Boolean = false

    /** 开局报到仪式模式：仅允许明确举手或中央活跃挥臂（或灵犀点击）的人加入，绝不乱锁沙发路人 */
    var readyLobbyActive: Boolean = false
        private set

    private var nextTrackId = 1
    private val tracks = mutableMapOf<Int, TrackState>()
    private val lockedIds = LinkedHashSet<Int>()
    private var lockedProfile: LockedProfile? = null
    private var lastVisiblePersons: List<TrackedPerson> = emptyList()
    private var lastActivePlayerSeenMs: Long = -1L

    @Synchronized
    fun beginReadyLobby(nowMs: Long = 0L) {
        readyLobbyActive = true
        handClaimEnabled = true
        lockedIds.clear()
        lockedProfile = null
        tracks.values.forEach {
            it.handRaiseAccumMs = 0L
            it.handRaiseActive = false
            it.activeCenterAccumMs = 0L
        }
        lastActivePlayerSeenMs = nowMs
    }

    @Synchronized
    fun finishReadyLobby(nowMs: Long = 0L) {
        readyLobbyActive = false
        handClaimEnabled = false
        lastActivePlayerSeenMs = nowMs
    }

    @Synchronized
    fun joinedReadyCount(): Int = lockedIds.count { it in tracks.keys }

    @Synchronized
    fun requiredReadyCount(): Int = when (mode) {
        PlayerSelectMode.LOCK_ONE -> 1
        PlayerSelectMode.LOCK_TWO -> 2
        PlayerSelectMode.ALL_PLAYERS -> 1
    }

    @Synchronized
    fun isReadyLobbyComplete(): Boolean = joinedReadyCount() >= requiredReadyCount()

    /** 返回已锁定主角连续离开镜头的毫秒数（供游戏 3.5 秒离场温柔暂停呼唤） */
    @Synchronized
    fun activePlayerMissingMs(nowMs: Long): Long {
        if (readyLobbyActive || lastActivePlayerSeenMs < 0L) return 0L
        return (nowMs - lastActivePlayerSeenMs).coerceAtLeast(0L)
    }

    @Synchronized
    fun setMode(newMode: PlayerSelectMode) {
        mode = newMode
        if (newMode == PlayerSelectMode.LOCK_ONE && lockedIds.size > 1) {
            val first = lockedIds.first()
            lockedIds.clear()
            lockedIds.add(first)
        }
    }

    @Synchronized
    fun reset() {
        tracks.clear()
        lockedIds.clear()
        lockedProfile = null
        lastVisiblePersons = emptyList()
        readyLobbyActive = false
        handClaimEnabled = false
        lastActivePlayerSeenMs = -1L
    }

    private fun isProfileSimilar(profile: LockedProfile, shoulderWidth: Float, headY: Float): Boolean {
        return abs(shoulderWidth - profile.shoulderWidth) <= 0.09f &&
            abs(headY - profile.headY) <= 0.18f
    }

    /** V34.0 明显为更高更宽的成年人（防止孩子离场时单身进镜的家长抢锁） */
    private fun isClearlyMuchLargerAdult(profile: LockedProfile, shoulderWidth: Float, headY: Float): Boolean {
        return headY < profile.headY - 0.22f && shoulderWidth > profile.shoulderWidth + 0.10f
    }

    @Synchronized
    fun update(rawPoses: List<List<NormPoint>>, nowMs: Long): List<TrackedPerson> {
        val candidates = rawPoses.mapNotNull { extractCandidate(it) }

        // 1. 清理长时间离开画面的旧轨迹（主角 2.6s 宽限期，旁观者 0.95s 宽限期）
        val expiredIds = tracks.values.filter { ts ->
            val maxGrace = if (ts.trackId in lockedIds) gracePeriodMs else bystanderGraceMs
            nowMs - ts.lastSeenMs > maxGrace
        }.map { it.trackId }
        for (id in expiredIds) {
            tracks.remove(id)
            lockedIds.remove(id)
        }

        // 清理过期的外貌重连档案
        lockedProfile?.let { prof ->
            if (nowMs - prof.lastSeenMs > reacquireMemoryMs) {
                lockedProfile = null
            }
        }

        // 2. 外观感知的全局最小代价二分匹配（中心距离 + 肩宽差 + 头高差，防止宝宝与大人交错串台）
        val trackList = tracks.values.toList()
        data class PairCost(val tIdx: Int, val cIdx: Int, val cost: Float)
        val pairs = ArrayList<PairCost>(trackList.size * candidates.size)
        for (ti in trackList.indices) {
            val tr = trackList[ti]
            for (ci in candidates.indices) {
                val c = candidates[ci]
                val spatialDist = hypot(tr.centerX - c.centerX, tr.centerY - c.centerY)
                val swDiff = abs(tr.shoulderWidth - c.shoulderWidth)
                val hyDiff = abs(tr.headY - c.headY)
                val bodyMismatchPenalty = if (swDiff > 0.11f || hyDiff > 0.18f) 0.45f else 0f
                val cost = spatialDist + swDiff * 1.6f + hyDiff * 0.85f + bodyMismatchPenalty
                if (spatialDist <= matchMaxDistance && cost <= matchMaxDistance + 0.18f) {
                    pairs.add(PairCost(ti, ci, cost))
                }
            }
        }
        pairs.sortBy { it.cost }

        val matchedTracks = HashSet<Int>()
        val matchedCands = HashSet<Int>()
        val assignments = mutableListOf<Pair<TrackState, RawCandidate>>()

        for (p in pairs) {
            if (p.tIdx in matchedTracks || p.cIdx in matchedCands) continue
            matchedTracks.add(p.tIdx)
            matchedCands.add(p.cIdx)
            assignments.add(trackList[p.tIdx] to candidates[p.cIdx])
        }

        // 3. 未匹配的新人分配持久化 trackId 与独立平滑器
        //    若匹配上已锁定主角 6s 内的外貌档案且目前 LOCK_ONE 丢失了主角，直接按原 trackId 无缝重连！
        val activeProfile = lockedProfile
        val canReacquire = mode == PlayerSelectMode.LOCK_ONE &&
            !readyLobbyActive &&
            activeProfile != null &&
            activeProfile.trackId !in tracks.keys &&
            nowMs - activeProfile.lastSeenMs <= reacquireMemoryMs

        for (ci in candidates.indices) {
            if (ci in matchedCands) continue
            val c = candidates[ci]
            val matchesLocked = canReacquire &&
                activeProfile != null &&
                (if (candidates.size >= 2) isProfileSimilar(activeProfile, c.shoulderWidth, c.headY)
                else !isClearlyMuchLargerAdult(activeProfile, c.shoulderWidth, c.headY)) &&
                activeProfile.trackId !in tracks.keys
            val id = if (matchesLocked) activeProfile!!.trackId else nextTrackId++
            val ts = TrackState(
                trackId = id,
                centerX = c.centerX,
                centerY = c.centerY,
                headY = c.headY,
                shoulderWidth = c.shoulderWidth,
                lastSeenMs = nowMs
            )
            tracks[id] = ts
            if (matchesLocked) {
                lockedIds.clear()
                lockedIds.add(id)
            }
            assignments.add(ts to c)
        }

        // 4. 更新每条轨迹的独立平滑骨骼、独立运动能量与漏桶式举手进度
        val activeAssignments = mutableListOf<Pair<TrackState, Triple<List<NormPoint>, Float, Float>>>()
        for ((ts, c) in assignments) {
            val dt = if (ts.lastUpdateMs >= 0L) (nowMs - ts.lastUpdateMs).coerceIn(16L, 400L) else 140L
            ts.lastUpdateMs = nowMs

            ts.centerX = ts.centerX * 0.35f + c.centerX * 0.65f
            ts.centerY = ts.centerY * 0.35f + c.centerY * 0.65f
            ts.headY = ts.headY * 0.35f + c.headY * 0.65f
            // V34.0 仅当双肩同时可见时更新肩宽，侧身单肩时保留历史肩宽，避免硬编码 0.13f 拉偏
            if (c.bothShouldersVis) {
                ts.shoulderWidth = ts.shoulderWidth * 0.4f + c.shoulderWidth * 0.6f
            }
            ts.lastSeenMs = nowMs

            val smoothedLm = ts.smoother.filter(c.landmarks)
            val energy = computeTrackMotion(ts, smoothedLm, dt)

            val isAlreadyLocked = ts.trackId in lockedIds
            val targetClaimMs = if (!readyLobbyActive && lockedIds.isNotEmpty() && !isAlreadyLocked) {
                claimSwitchMs
            } else {
                handClaimMs
            }

            if (c.raisingHand) {
                ts.handRaiseAccumMs = (ts.handRaiseAccumMs + dt).coerceAtMost(targetClaimMs + 200L)
                ts.handRaiseActive = true
            } else {
                // 漏桶缓降：单帧掉点不归零，防止 3 岁宝宝举手稍微晃一下就被打回原点
                ts.handRaiseAccumMs = (ts.handRaiseAccumMs - (dt * 0.6f).toLong()).coerceAtLeast(0L)
                if (ts.handRaiseAccumMs == 0L) ts.handRaiseActive = false
            }

            // 报到阶段额外支持：宝宝在中央框内连续挥臂活跃满 0.9s 亦可自动报到（静止不动绝不误锁！）
            if (readyLobbyActive && !isAlreadyLocked && abs(ts.centerX - 0.5f) <= 0.26f && energy >= 0.028f) {
                ts.activeCenterAccumMs = (ts.activeCenterAccumMs + dt).coerceAtMost(lobbyActiveWaveMs + 200L)
            } else {
                ts.activeCenterAccumMs = (ts.activeCenterAccumMs - (dt * 0.5f).toLong()).coerceAtLeast(0L)
            }

            val raiseProg = (ts.handRaiseAccumMs.toFloat() / targetClaimMs).coerceIn(0f, 1f)
            val waveProg = if (readyLobbyActive) (ts.activeCenterAccumMs.toFloat() / lobbyActiveWaveMs).coerceIn(0f, 1f) else 0f
            val claimProg = maxOf(raiseProg, waveProg)

            if (readyLobbyActive && (ts.handRaiseAccumMs >= handClaimMs || ts.activeCenterAccumMs >= lobbyActiveWaveMs)) {
                if (ts.trackId !in lockedIds && lockedIds.size < requiredReadyCount()) {
                    lockedIds.add(ts.trackId)
                }
                ts.handRaiseAccumMs = 0L
                ts.handRaiseActive = false
                ts.activeCenterAccumMs = 0L
            } else if (!readyLobbyActive && handClaimEnabled && ts.handRaiseAccumMs >= targetClaimMs) {
                claimTrack(ts.trackId)
                handClaimEnabled = false
                ts.handRaiseAccumMs = 0L
                ts.handRaiseActive = false
            }

            activeAssignments.add(ts to Triple(smoothedLm, energy, claimProg))
        }

        // 5. 自动选主角策略（彻底去除大人肩宽偏置，并尊重 6s LockedProfile 防止跳去锁定大人！）
        val liveIds = activeAssignments.map { it.first.trackId }.toSet()
        lockedIds.retainAll { it in tracks.keys }
        val liveLockedCount = lockedIds.count { it in liveIds }

        val desiredCount = when (mode) {
            PlayerSelectMode.LOCK_ONE -> 1
            PlayerSelectMode.LOCK_TWO -> 2
            PlayerSelectMode.ALL_PLAYERS -> activeAssignments.size
        }

        if (!readyLobbyActive && mode != PlayerSelectMode.ALL_PLAYERS && liveLockedCount < desiredCount && activeAssignments.isNotEmpty()) {
            val prof = lockedProfile
            val profileStillActive = mode == PlayerSelectMode.LOCK_ONE &&
                prof != null &&
                nowMs - prof.lastSeenMs <= reacquireMemoryMs

            val eligible = activeAssignments.filter { (ts, triple) ->
                if (ts.trackId in lockedIds) return@filter false
                // 锁定保护：6s 记忆期内多人场景严格匹配相似外貌；单人蹲下/靠近不自锁，仅拒绝明显更高更宽的大人
                if (profileStillActive && prof != null) {
                    if (activeAssignments.size >= 2) {
                        isProfileSimilar(prof, ts.shoulderWidth, ts.headY)
                    } else {
                        !isClearlyMuchLargerAdult(prof, ts.shoulderWidth, ts.headY)
                    }
                } else {
                    // 仅剩画面边缘静止路人时保持暂停等待，不随意抢锁
                    val edgeStaticBystander = abs(ts.centerX - 0.5f) > 0.30f && triple.second < 0.012f && !ts.handRaiseActive
                    !edgeStaticBystander
                }
            }

            val ranked = eligible.sortedByDescending { (ts, triple) ->
                val raisedBonus = if (ts.handRaiseActive || ts.handRaiseAccumMs > 0L) 2.4f else 0f
                val motionBonus = (triple.second * 18f).coerceAtMost(1.6f)
                val centerBonus = (1f - abs(ts.centerX - 0.5f) * 1.4f).coerceAtLeast(0f) * 0.9f
                val childProportionBonus = if (ts.headY >= 0.42f && ts.shoulderWidth in 0.06f..0.24f) 1.0f else 0f
                val edgeStaticPenalty = if (abs(ts.centerX - 0.5f) > 0.25f && triple.second < 0.008f) 0.7f else 0f
                raisedBonus + motionBonus + centerBonus + childProportionBonus - edgeStaticPenalty
            }
            for ((ts, _) in ranked) {
                if (lockedIds.count { it in liveIds } >= desiredCount) break
                lockedIds.add(ts.trackId)
            }
        }

        // 6. 构建输出列表（按画面坐标稳定编号 1, 2, 3，方便老人辨认）
        val sortedForDisplay = activeAssignments.sortedBy { it.first.centerX }
        val activeOrderedIds = when {
            readyLobbyActive -> lockedIds.filter { it in liveIds }
            mode == PlayerSelectMode.ALL_PLAYERS -> sortedForDisplay.map { it.first.trackId }
            mode == PlayerSelectMode.LOCK_TWO -> lockedIds.filter { it in liveIds }.take(2)
            else -> lockedIds.filter { it in liveIds }.take(1)
        }
        val primaryId = activeOrderedIds.firstOrNull()
        if (primaryId != null) {
            // 仅在当前帧真实匹配到活跃主角时更新 lastActivePlayerSeenMs（确保 3.5s 离场呼唤语义准确）
            lastActivePlayerSeenMs = nowMs
            tracks[primaryId]?.let { ts ->
                lockedProfile = LockedProfile(
                    trackId = ts.trackId,
                    colorSlot = 0,
                    shoulderWidth = ts.shoulderWidth,
                    headY = ts.headY,
                    centerX = ts.centerX,
                    centerY = ts.centerY,
                    lastSeenMs = nowMs
                )
            }
        }

        val result = sortedForDisplay.mapIndexed { displayIdx, (ts, triple) ->
            val lm = triple.first
            val nose = lm[0]
            val ls = lm[11]
            val rs = lm[12]
            val le = lm[7]
            val re = lm[8]
            val sVis = ls.visibility >= 0.26f && rs.visibility >= 0.26f
            val shY = if (sVis) (ls.y + rs.y) * 0.5f else (nose.y + 0.14f).coerceAtMost(0.9f)
            val shW = if (sVis) hypot(ls.x - rs.x, ls.y - rs.y) else ts.shoulderWidth
            val earW = if (le.visibility >= 0.30f && re.visibility >= 0.30f) hypot(le.x - re.x, le.y - re.y) else 0f
            val h2s = (shY - nose.y).coerceIn(0.06f, 0.22f)
            val reachTop = (nose.y - h2s * 1.15f).coerceIn(0.12f, 0.48f)
            val reachBottom = (shY + h2s * 0.85f).coerceIn(reachTop + 0.18f, 0.78f)

            val activeSlot = activeOrderedIds.indexOf(ts.trackId)
            val person = TrackedPerson(
                trackId = ts.trackId,
                displayNumber = displayIdx + 1,
                landmarks = lm,
                centerX = ts.centerX,
                centerY = ts.centerY,
                headX = nose.x,
                headY = nose.y,
                shoulderY = shY,
                shoulderWidth = shW,
                earWidth = earW,
                reachTopY = reachTop,
                reachBottomY = reachBottom,
                motionEnergy = triple.second,
                isActive = activeSlot >= 0,
                isPrimary = ts.trackId == primaryId,
                colorSlot = activeSlot,
                raisingHand = ts.handRaiseActive,
                claimProgress = if (readyLobbyActive || handClaimEnabled) triple.third else 0f
            )
            ts.lastPerson = person
            person
        }

        lastVisiblePersons = result
        return result
    }

    /** 灵犀指针/触控直接点画面中的某个人 -> 立刻锁定为当前主角（双人模式下则加入/替换双人组） */
    @Synchronized
    fun selectAtScreenNorm(screenX: Float, screenY: Float, mirrorX: Boolean): TrackedPerson? {
        val visible = lastVisiblePersons
        if (visible.isEmpty()) return null
        val camX = if (mirrorX) 1f - screenX else screenX
        var best: TrackedPerson? = null
        var bestDist = Float.MAX_VALUE
        for (p in visible) {
            val dHead = hypot(p.headX - camX, p.headY - screenY)
            val dTorso = hypot(p.centerX - camX, p.centerY - screenY)
            val d = minOf(dHead, dTorso)
            if (d < bestDist) {
                bestDist = d
                best = p
            }
        }
        val chosen = best ?: return null
        if (bestDist > 0.28f) return null
        claimTrack(chosen.trackId)
        updateProfileFromTrackId(chosen.trackId)
        handClaimEnabled = false
        return chosen
    }

    /** 遥控器一键「换玩家」：在当前画面所有人物之间按从左到右循环切换主角 */
    @Synchronized
    fun cycleNextPlayer(mirrorX: Boolean): TrackedPerson? {
        val visible = lastVisiblePersons
        if (visible.isEmpty()) return null
        val ordered = visible.sortedBy { if (mirrorX) 1f - it.centerX else it.centerX }
        val curPrimaryId = lockedIds.firstOrNull { id -> ordered.any { it.trackId == id } }
        val curIdx = ordered.indexOfFirst { it.trackId == curPrimaryId }
        val next = ordered[(curIdx + 1) % ordered.size]
        if (mode == PlayerSelectMode.ALL_PLAYERS) {
            mode = PlayerSelectMode.LOCK_ONE
        }
        claimTrack(next.trackId)
        updateProfileFromTrackId(next.trackId)
        handClaimEnabled = false
        return next
    }

    private fun updateProfileFromTrackId(trackId: Int) {
        tracks[trackId]?.let { ts ->
            lockedProfile = LockedProfile(
                trackId = ts.trackId,
                colorSlot = 0,
                shoulderWidth = ts.shoulderWidth,
                headY = ts.headY,
                centerX = ts.centerX,
                centerY = ts.centerY,
                lastSeenMs = ts.lastSeenMs
            )
        }
    }

    private fun claimTrack(trackId: Int) {
        when (mode) {
            PlayerSelectMode.LOCK_ONE -> {
                lockedIds.clear()
                lockedIds.add(trackId)
            }
            PlayerSelectMode.LOCK_TWO -> {
                if (trackId in lockedIds && lockedIds.size > 1) {
                    val others = lockedIds.filter { it != trackId }
                    lockedIds.clear()
                    lockedIds.add(trackId)
                    lockedIds.addAll(others.take(1))
                } else {
                    val existingFirst = lockedIds.firstOrNull()
                    lockedIds.clear()
                    lockedIds.add(trackId)
                    if (existingFirst != null && existingFirst != trackId) {
                        lockedIds.add(existingFirst)
                    }
                }
            }
            PlayerSelectMode.ALL_PLAYERS -> {
                lockedIds.clear()
                lockedIds.add(trackId)
            }
        }
    }

    private fun extractCandidate(lm: List<NormPoint>): RawCandidate? {
        if (lm.size < 21) return null
        val nose = lm[0]
        val ls = lm[11]
        val rs = lm[12]
        val le = lm[7]
        val re = lm[8]
        val lw = lm[15]
        val rw = lm[16]

        val bothShouldersVis = ls.visibility >= 0.26f && rs.visibility >= 0.26f
        val oneShoulderVis = ls.visibility >= 0.26f || rs.visibility >= 0.26f
        if (!bothShouldersVis && !oneShoulderVis && nose.visibility < 0.30f) return null

        val cx = when {
            bothShouldersVis -> (ls.x + rs.x) * 0.5f
            nose.visibility >= 0.30f -> nose.x
            ls.visibility >= 0.26f -> ls.x
            else -> rs.x
        }
        val shY = when {
            bothShouldersVis -> (ls.y + rs.y) * 0.5f
            ls.visibility >= 0.26f -> ls.y
            rs.visibility >= 0.26f -> rs.y
            else -> (nose.y + 0.14f).coerceAtMost(0.9f)
        }
        val cy = (nose.y + shY) * 0.5f
        val shW = if (bothShouldersVis) hypot(ls.x - rs.x, ls.y - rs.y) else 0.13f
        val earW = if (le.visibility >= 0.30f && re.visibility >= 0.30f) hypot(le.x - re.x, le.y - re.y) else 0f

        // V34.0 按头肩距比例自适应举手线，既兼容 3 岁短臂，也防止沙发大人摸下巴误触发
        val h2s = (shY - nose.y).coerceIn(0.04f, 0.22f)
        val raiseLineY = if (nose.visibility >= 0.30f && shY > nose.y) nose.y + h2s * 0.35f else shY - 0.02f
        val raising = (lw.visibility >= 0.28f && (lw.y < shY - 0.02f || lw.y < raiseLineY)) ||
            (rw.visibility >= 0.28f && (rw.y < shY - 0.02f || rw.y < raiseLineY))

        return RawCandidate(
            landmarks = lm,
            centerX = cx,
            centerY = cy,
            headX = nose.x,
            headY = nose.y,
            shoulderY = shY,
            shoulderWidth = shW,
            bothShouldersVis = bothShouldersVis,
            earWidth = earW,
            raisingHand = raising
        )
    }

    private fun computeTrackMotion(ts: TrackState, lm: List<NormPoint>, dtMs: Long): Float {
        val indices = intArrayOf(0, 11, 12, 13, 14, 15, 16)
        val cur = indices.map { lm[it] }
        val prev = ts.prevMotionPts
        ts.prevMotionPts = cur
        if (prev == null || prev.size != cur.size) return 0f
        var sum = 0f
        var cnt = 0
        for (i in cur.indices) {
            if (cur[i].visibility >= 0.3f && prev[i].visibility >= 0.3f) {
                sum += hypot(cur[i].x - prev[i].x, cur[i].y - prev[i].y)
                cnt++
            }
        }
        if (cnt == 0) return 0f
        // V34.0 按 dt 与肩宽归一化运动能量，消除远近距离与帧率波动差异
        val rawAvg = sum / cnt
        val normScale = (0.15f / maxOf(ts.shoulderWidth, 0.07f)).coerceIn(0.45f, 2.0f)
        val dtScale = (100f / dtMs.coerceIn(16L, 400L).toFloat()).coerceIn(0.25f, 4.0f)
        return rawAvg * normScale * dtScale
    }
}
