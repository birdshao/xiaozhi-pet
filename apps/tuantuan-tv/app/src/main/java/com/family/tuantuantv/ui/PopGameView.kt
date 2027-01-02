package com.family.tuantuantv.ui

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import android.os.SystemClock
import android.util.AttributeSet
import android.view.MotionEvent
import android.view.View
import com.family.tuantuantv.core.AgeTier
import com.family.tuantuantv.game.PopGamePhysics
import com.family.tuantuantv.library.EncyclopediaCard
import com.family.tuantuantv.library.EncyclopediaCatalog
import com.family.tuantuantv.vision.TrackedPerson
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin
import kotlin.random.Random

/**
 * V3.0 水彩绘本风「魔法百科拍拍乐」60 FPS 体感画布：
 * - Ready-Gate 开局报到区：站到中央虚线框内举起小手 0.7s（或灵犀点选人物）即刻锁定主角，杜绝误锁沙发旁观者；
 * - 防秒破 & 空间多样性：新泡泡拥有 0.45s 浮现保护期，并强制远离当前活跃玩家双手 >= 2.2 倍泡泡半径，左右高低交替生成；
 * - 离场温柔暂停：主角离开画面超 3.5 秒时柔和提示等待归队，绝不乱爆。
 */
class PopGameView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : View(context, attrs) {

    interface Listener {
        fun onCardPopped(card: EncyclopediaCard, totalPops: Int, targetHit: Boolean)
        fun onNewDirective(card: EncyclopediaCard)
        fun onTapScreenNormalized(normX: Float, normY: Float)
    }

    private data class FloatingBubble(
        val card: EncyclopediaCard,
        var normX: Float,
        var normY: Float,
        val phase: Float,
        val bgColor: Int,
        val bitmap: Bitmap?,
        var spawnScale: Float = 0.12f,
        var spawnAgeSec: Float = 0f
    )

    private data class Spark(
        var x: Float, var y: Float, var vx: Float, var vy: Float, val color: Int, var life: Float, var size: Float
    )

    private data class PopRing(
        val x: Float, val y: Float, var radius: Float, val color: Int, var alpha: Float
    )

    private data class RisingStar(
        var x: Float, var y: Float, var life: Float
    )

    var listener: Listener? = null
    var mirrorX: Boolean = true
    var ageTier: AgeTier = AgeTier.SPROUT

    /** V3.0 Ready-Gate 报到状态（为 true 时展示中央水彩报到框，暂不生成泡泡） */
    @Volatile var readyLobbyActive: Boolean = false
    @Volatile var readyJoinedCount: Int = 0
    @Volatile var readyRequiredCount: Int = 1

    /** V3.0 主角离场超 3.5 秒时温柔暂停碰撞 */
    @Volatile var playerMissingPaused: Boolean = false

    /** V33.0 通关庆祝期间暂停泡泡碰撞，防止剩余泡泡触发二次语音打断通关回调造成卡死 */
    @Volatile var roundCelebratingPaused: Boolean = false

    private var catalog: EncyclopediaCatalog? = null
    private var cardPool: List<EncyclopediaCard> = emptyList()
    private val bubbles = mutableListOf<FloatingBubble>()
    private val sparks = mutableListOf<Spark>()
    private val popRings = mutableListOf<PopRing>()
    private val risingStars = mutableListOf<RisingStar>()
    private var targetCardId: String? = null
    private var pops = 0
    private var tick = 0f
    private var spawnSlotCursor = 0
    private var lastDrawMs = 0L
    private var lastPopMs = 0L
    private val sweptCollider = PopGamePhysics.SweptCollisionTracker()

    @Volatile private var imageW = 320
    @Volatile private var imageH = 240
    private val displayRect = RectF()
    @Volatile private var trackedPersons: List<TrackedPerson> = emptyList()
    // V24.0 适配 3 岁宝宝真实身高与高挂电视摄像头：允许泡泡下探至画面 0.80 处，彻底解决「拍不到」
    @Volatile private var reachTopY = 0.28f
    @Volatile private var reachBottomY = 0.78f

    private val palette = intArrayOf(
        Color.parseColor("#E37D6F"), Color.parseColor("#EFA94A"),
        Color.parseColor("#6AA4CF"), Color.parseColor("#5C9E78"),
        Color.parseColor("#9A8EC4"), Color.parseColor("#E89B63")
    )
    private val playerColors = intArrayOf(
        Color.parseColor("#EFA94A"), // 玩家1：暖蜜金
        Color.parseColor("#E37D6F"), // 玩家2：珊瑚粉
        Color.parseColor("#6AA4CF")  // 玩家3：绘本天蓝
    )

    private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
    }
    private val dashedPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
    }
    private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textAlign = Paint.Align.CENTER
        isFakeBoldText = true
    }
    private val clipPath = Path()

    fun configure(catalog: EncyclopediaCatalog, cards: List<EncyclopediaCard>, tier: AgeTier, spawnNow: Boolean = true) {
        this.catalog = catalog
        this.cardPool = cards
        this.ageTier = tier
        this.pops = 0
        this.spawnSlotCursor = 0
        this.lastDrawMs = 0L
        sweptCollider.reset()
        bubbles.clear()
        sparks.clear()
        popRings.clear()
        risingStars.clear()
        targetCardId = null
        if (spawnNow) {
            spawnInitialBubbles()
            pickNextDirective()
        }
        invalidate()
    }

    fun startBubblesIfEmpty() {
        if (bubbles.isEmpty() && cardPool.isNotEmpty()) {
            spawnInitialBubbles()
            pickNextDirective()
            invalidate()
        }
    }

    fun updatePersons(persons: List<TrackedPerson>, imgW: Int, imgH: Int) {
        trackedPersons = persons
        if (imgW > 0 && imgH > 0) {
            imageW = imgW
            imageH = imgH
        }
        val activePersons = persons.filter { it.isActive }
        if (activePersons.isNotEmpty()) {
            val (nextTop, nextBottom) = PopGamePhysics.computeChildBubbleYRange(activePersons)
            reachTopY = reachTopY * 0.85f + nextTop * 0.15f
            reachBottomY = reachBottomY * 0.85f + nextBottom * 0.15f
        }
        postInvalidateOnAnimation()
    }

    override fun performClick(): Boolean {
        super.performClick()
        return true
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        if (event.action == MotionEvent.ACTION_DOWN) {
            performClick()
            updateDisplayRect()
            if (displayRect.width() > 1f && displayRect.height() > 1f) {
                val nx = ((event.x - displayRect.left) / displayRect.width()).coerceIn(0f, 1f)
                val ny = ((event.y - displayRect.top) / displayRect.height()).coerceIn(0f, 1f)
                listener?.onTapScreenNormalized(nx, ny)
                return true
            }
        }
        return super.onTouchEvent(event)
    }

    private val reusableClaimRect = RectF()

    private fun spawnInitialBubbles() {
        if (cardPool.isEmpty()) return
        bubbles.add(createBubble(preferLeft = true, avoidIndex = -1))
        bubbles.add(createBubble(preferLeft = false, avoidIndex = -1))
        bubbles.add(createBubble(preferLeft = true, avoidIndex = -1))
    }

    /**
     * V33.0 左/中/右三槽位均匀生成 + 4:3 裁切安全可见区映射（确保泡泡绝不撞顶栏/底栏或飞出屏幕！）
     */
    private fun createBubble(preferLeft: Boolean, avoidIndex: Int): FloatingBubble {
        val existingCardIds = bubbles.mapIndexedNotNull { idx, b -> if (idx != avoidIndex) b.card.id else null }.toSet()
        val distinctCandidates = cardPool.filter { it.id !in existingCardIds }
        val pool = if (distinctCandidates.isNotEmpty()) distinctCandidates else cardPool
        val card = pool[Random.nextInt(pool.size)]

        val activeHandNorms = PopGamePhysics.extractHandTouchPoints(
            trackedPersons = trackedPersons,
            toScreenX = { nx -> if (mirrorX) 1f - nx else nx },
            toScreenY = { ny -> ny }
        ).map { it.x to it.y }

        val otherBubbles = bubbles.mapIndexedNotNull { idx, b -> if (idx != avoidIndex) b else null }
        val density = resources.displayMetrics.density
        val dw = if (displayRect.width() > 100f) displayRect.width() else 1280f
        val dh = if (displayRect.height() > 100f) displayRect.height() else 720f
        val bubbleRpx = ageTier.balloonRadiusDp * density * 1.12f
        val minSafeHandDistPx = (bubbleRpx * 2.35f).coerceIn(140f * density, 320f * density)
        val minSafeBubbleDistPx = (bubbleRpx * 2.25f).coerceIn(140f * density, 320f * density)

        val slot = spawnSlotCursor % 3
        val preferHigh = (spawnSlotCursor % 2 == 0)
        spawnSlotCursor++

        // 计算考虑 4:3 裁切、顶/底栏及泡泡底部文字标签（+30dp）后的真实安全可见 normY 区间
        val safeTopNorm: Float
        val safeBottomNorm: Float
        if (width > 100 && height > 100 && displayRect.height() > 100f) {
            val topPx = maxOf(displayRect.top, 92f * density) + bubbleRpx
            val bottomPx = minOf(displayRect.bottom, height - 118f * density) - (bubbleRpx + 30f * density)
            safeTopNorm = ((topPx - displayRect.top) / displayRect.height()).coerceIn(0.18f, 0.48f)
            safeBottomNorm = ((bottomPx - displayRect.top) / displayRect.height()).coerceIn(safeTopNorm + 0.14f, 0.78f)
        } else {
            safeTopNorm = 0.24f
            safeBottomNorm = if (ageTier == AgeTier.SPROUT) 0.76f else 0.74f
        }
        val effTopY = reachTopY.coerceIn(safeTopNorm, safeBottomNorm - 0.12f)
        val effBottomY = reachBottomY.coerceIn(effTopY + 0.12f, safeBottomNorm)
        val spanY = (effBottomY - effTopY).coerceAtLeast(0.14f)

        val defaultX = when (slot) {
            0 -> 0.24f
            1 -> 0.50f
            else -> 0.76f
        }
        var bestX = defaultX
        var bestY = ((effTopY + effBottomY) * 0.5f).coerceIn(safeTopNorm, safeBottomNorm)
        var bestScore = -1f

        for (attempt in 0 until 12) {
            val useSlot = if (attempt < 6) slot else (slot + attempt) % 3
            val candX = when (useSlot) {
                0 -> Random.nextFloat() * 0.16f + 0.16f
                1 -> Random.nextFloat() * 0.16f + 0.42f
                else -> Random.nextFloat() * 0.16f + 0.68f
            }
            val yFrac = if ((preferHigh && attempt % 2 == 0) || (!preferHigh && attempt % 2 == 1)) {
                Random.nextFloat() * 0.45f
            } else {
                0.45f + Random.nextFloat() * 0.55f
            }
            val candY = (effTopY + yFrac * spanY).coerceIn(safeTopNorm, safeBottomNorm)

            // V34.0 在真实像素空间计算安全间距，避免 16:9 宽屏各向异性导致的水平/垂直碰撞偏差
            val minHandD = if (activeHandNorms.isEmpty()) 9999f else {
                activeHandNorms.minOf { (hx, hy) -> hypot((candX - hx) * dw, (candY - hy) * dh) }
            }
            val minBubD = if (otherBubbles.isEmpty()) 9999f else {
                otherBubbles.minOf { ob -> hypot((candX - ob.normX) * dw, (candY - ob.normY) * dh) }
            }
            if (minHandD >= minSafeHandDistPx && minBubD >= minSafeBubbleDistPx) {
                bestX = candX
                bestY = candY
                break
            }
            val score = minHandD * 1.4f + minBubD
            if (score > bestScore) {
                bestScore = score
                bestX = candX
                bestY = candY
            }
        }

        val color = card.colorHex?.let {
            try { Color.parseColor(it) } catch (_: Exception) { palette[Random.nextInt(palette.size)] }
        } ?: palette[Random.nextInt(palette.size)]
        return FloatingBubble(
            card = card,
            normX = bestX,
            normY = bestY,
            phase = Random.nextFloat() * 6.28f,
            bgColor = color,
            bitmap = catalog?.loadBitmap(card),
            spawnScale = 0.12f,
            spawnAgeSec = 0f
        )
    }

    private fun pickNextDirective() {
        if (!ageTier.directiveMode || bubbles.isEmpty()) {
            targetCardId = null
            return
        }
        val chosen = bubbles[Random.nextInt(bubbles.size)].card
        targetCardId = chosen.id
        listener?.onNewDirective(chosen)
    }

    private fun updateDisplayRect() {
        val vw = width.toFloat()
        val vh = height.toFloat()
        if (vw <= 0f || vh <= 0f) return
        val vr = vw / vh
        val ir = imageW.toFloat() / imageH.toFloat()
        if (ir > vr) {
            val dw = vh * ir
            displayRect.set((vw - dw) / 2f, 0f, (vw + dw) / 2f, vh)
        } else {
            val dh = vw / ir
            displayRect.set(0f, (vh - dh) / 2f, vw, (vh + dh) / 2f)
        }
    }

    private fun sx(nx: Float): Float = displayRect.left + (if (mirrorX) 1f - nx else nx) * displayRect.width()
    private fun sy(ny: Float): Float = displayRect.top + ny * displayRect.height()

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        updateDisplayRect()
        if (displayRect.width() <= 0f) return

        val nowMs = SystemClock.uptimeMillis()
        val dtSec = PopGamePhysics.clampDtSec(nowMs, lastDrawMs)
        lastDrawMs = nowMs
        tick += dtSec * 3.4f * ageTier.balloonSpeedMul
        val density = resources.displayMetrics.density

        // 0. 温暖水彩绘本柔光边框
        strokePaint.color = if (readyLobbyActive) Color.parseColor("#CC7CB88E") else Color.parseColor("#AAFAF3E6")
        strokePaint.strokeWidth = 14f * density
        canvas.drawRect(0f, 0f, width.toFloat(), height.toFloat(), strokePaint)

        // 1. Ready-Gate 报到阶段：绘制中央站位虚线框与人物报到进度环
        if (readyLobbyActive) {
            sweptCollider.reset()
            drawReadyLobbyOverlay(canvas, density)
            postInvalidateOnAnimation()
            return
        }

        // 2. 绘制每个人头顶身份徽章 + 通过纯 Kotlin 内核提取外推掌心光环与 Swept 扫掠碰撞点（彻底隔离旁观路人！）
        val touchPts = PopGamePhysics.extractHandTouchPoints(trackedPersons, ::sx, ::sy)
        val multiInRoom = trackedPersons.size > 1
        for (person in trackedPersons) {
            val lm = person.landmarks
            if (lm.size < 21) continue

            val headScreenX = sx(person.headX)
            val headScreenY = (sy(person.headY) - 46f * density).coerceIn(72f * density, height - 60f * density)

            if (person.isActive) {
                val pColor = playerColors[person.colorSlot.coerceIn(0, playerColors.lastIndex)]
                if (multiInRoom || person.colorSlot > 0 || person.claimProgress > 0.05f) {
                    val label = if (person.colorSlot == 0 && !multiInRoom) "★ 主角" else "★ 玩家${person.colorSlot + 1}"
                    drawPlayerBadge(canvas, headScreenX, headScreenY, label, pColor, Color.WHITE, 1f, density)
                }
            } else {
                val label = if (person.claimProgress > 0.05f) "举手接管中…" else "旁观 · 点我切换"
                drawPlayerBadge(
                    canvas, headScreenX, headScreenY, label,
                    Color.parseColor("#B8FFFBF2"), DesignTokens.MUTED_COCOA, 0.85f, density
                )
                if (person.claimProgress > 0.05f) {
                    strokePaint.color = DesignTokens.WARM_YELLOW
                    strokePaint.strokeWidth = 4f * density
                    val rr = 28f * density
                    reusableClaimRect.set(headScreenX - rr, headScreenY - rr, headScreenX + rr, headScreenY + rr)
                    canvas.drawArc(reusableClaimRect, -90f, 360f * person.claimProgress, false, strokePaint)
                }
            }
        }

        // 在外推掌心点（而非滞后的手腕）绘制三层柔和发光光环，让 3 岁宝宝直观看到自己手掌的准确触碰点
        for (pt in touchPts) {
            if (!pt.isPalmHalo) continue
            val pColor = playerColors[pt.colorSlot.coerceIn(0, playerColors.lastIndex)]
            val pulse = 32f * density * 0.56f + sin(tick * 3.2f) * 3.5f * density
            val r = Color.red(pColor); val g = Color.green(pColor); val b = Color.blue(pColor)
            fillPaint.color = Color.argb(52, r, g, b)
            canvas.drawCircle(pt.x, pt.y, pulse * 1.48f, fillPaint)
            fillPaint.color = Color.argb(102, r, g, b)
            canvas.drawCircle(pt.x, pt.y, pulse * 1.06f, fillPaint)
            fillPaint.color = Color.argb(165, r, g, b)
            canvas.drawCircle(pt.x, pt.y, pulse * 0.72f, fillPaint)
            strokePaint.color = Color.parseColor("#EEFFFFFF")
            strokePaint.strokeWidth = 3.4f * density
            canvas.drawCircle(pt.x, pt.y, pulse * 0.72f, strokePaint)
        }

        // 3. 绘制水彩虹彩泡泡 + 0.22s 浮现保护期 + 扫掠线段碰撞（反穿模） + 近手微膨胀提示
        val baseRadius = ageTier.balloonRadiusDp * density * 1.12f
        val hitIndices = mutableListOf<Int>()
        for (i in bubbles.indices) {
            val b = bubbles[i]
            b.spawnAgeSec += dtSec
            val ageRatio = (b.spawnAgeSec / PopGamePhysics.POPPABLE_AGE_SEC).coerceIn(0f, 1f)
            // 弹性弹出动画：前 0.22s 从 0.25 轻快弹至 1.0
            b.spawnScale = if (ageRatio >= 1f) 1f else 0.25f + 0.75f * (1f - (1f - ageRatio) * (1f - ageRatio))
            val isTarget = targetCardId == null || targetCardId == b.card.id
            val cx = displayRect.left + b.normX * displayRect.width() + cos(tick * 0.9f + b.phase) * 8f * density
            val cy = displayRect.top + b.normY * displayRect.height() + sin(tick * 1.2f + b.phase) * 14f * density
            val nearDist = sweptCollider.nearestHandDistance(cx, cy, touchPts)
            val approxR = baseRadius * b.spawnScale
            val nearHint = nearDist <= approxR * PopGamePhysics.NEAR_HAND_HINT_MUL
            val breathe = when {
                nearHint -> 1.11f + sin(tick * 5f) * 0.03f
                isTarget && targetCardId != null -> 1.07f + sin(tick * 3f) * 0.04f
                else -> 1f + sin(tick * 1.6f + b.phase) * 0.025f
            }
            val r = approxR * breathe

            var hit = false
            if (!playerMissingPaused && !roundCelebratingPaused &&
                hitIndices.isEmpty() && (nowMs - lastPopMs >= 200L) &&
                b.spawnAgeSec >= PopGamePhysics.POPPABLE_AGE_SEC
            ) {
                hit = sweptCollider.checkBubbleHit(
                    cx = cx,
                    cy = cy,
                    bubbleRadiusPx = r,
                    currentPoints = touchPts,
                    nowMs = nowMs
                )
            }
            if (hit) {
                lastPopMs = nowMs
                hitIndices.add(i)
                spawnPopCelebration(cx, cy, r, b.bgColor)
                risingStars.add(RisingStar(cx, cy, 1.0f))
                pops++
                listener?.onCardPopped(b.card, pops, isTarget)
            } else {
                drawWatercolorBubble(canvas, b, cx, cy, r, (isTarget && targetCardId != null) || nearHint, density)
            }
        }
        sweptCollider.commitFrame(touchPts, nowMs)

        if (hitIndices.isNotEmpty() && !roundCelebratingPaused) {
            for (idx in hitIndices) {
                bubbles[idx] = createBubble(preferLeft = (idx % 2 == 0), avoidIndex = idx)
            }
            pickNextDirective()
        }

        // 4. 拍破扩散光波环
        val ringIt = popRings.iterator()
        while (ringIt.hasNext()) {
            val pr = ringIt.next()
            pr.radius += 7.5f * density
            pr.alpha -= 0.06f
            if (pr.alpha <= 0f) ringIt.remove() else {
                strokePaint.color = pr.color
                strokePaint.alpha = (pr.alpha * 220).toInt().coerceIn(0, 255)
                strokePaint.strokeWidth = 5f * density * pr.alpha
                canvas.drawCircle(pr.x, pr.y, pr.radius, strokePaint)
            }
        }
        strokePaint.alpha = 255

        // 5. 水彩花瓣礼花粒子
        val iter = sparks.iterator()
        while (iter.hasNext()) {
            val s = iter.next()
            s.x += s.vx
            s.y += s.vy
            s.vy += 0.42f
            s.life -= 0.036f
            if (s.life <= 0f) iter.remove() else {
                fillPaint.color = s.color
                fillPaint.alpha = (s.life * 245).toInt().coerceIn(0, 255)
                canvas.drawCircle(s.x, s.y, s.size * s.life, fillPaint)
            }
        }
        fillPaint.alpha = 255

        // 5.5 V24.0 每拍破一个泡泡升起金色「★ +1」星星特效，给 3 岁宝宝即时正反馈！
        val starIt = risingStars.iterator()
        while (starIt.hasNext()) {
            val st = starIt.next()
            st.y -= 3.2f * density
            st.life -= 0.024f
            if (st.life <= 0f) {
                starIt.remove()
            } else {
                textPaint.textSize = (30f + (1f - st.life) * 10f) * density
                textPaint.color = DesignTokens.WARM_YELLOW
                textPaint.alpha = (st.life * 255).toInt().coerceIn(0, 255)
                canvas.drawText("★ +1", st.x, st.y, textPaint)
            }
        }
        textPaint.alpha = 255

        // 6. 主角离场 > 3.5s 温柔呼唤卡片
        if (playerMissingPaused) {
            drawFloatingNoticeCard(
                canvas, density,
                title = "咦，团团找不到圆圆啦！",
                subtitle = "快回到画面中间，魔法泡泡都在等你哦~"
            )
        }

        postInvalidateOnAnimation()
    }

    private fun drawReadyLobbyOverlay(canvas: Canvas, density: Float) {
        // V34.3 报到提示卡与顶部按钮栏、下方橙色虚线站位框严格留足净空，零重叠
        val cardH = 78f * density
        val cardTop = maxOf(height * 0.185f, 102f * density)
        val cy = cardTop + cardH / 2f
        val boxTop = cardTop + cardH + 16f * density
        val standBox = RectF(width * 0.24f, boxTop, width * 0.76f, height - 86f * density)
        fillPaint.color = Color.parseColor("#24FFFBF2")
        canvas.drawRoundRect(standBox, 36f * density, 36f * density, fillPaint)

        val pulse = 0.75f + sin(tick * 2.5f) * 0.25f
        dashedPaint.color = DesignTokens.WARM_YELLOW
        dashedPaint.alpha = (220 * pulse).toInt().coerceIn(130, 245)
        dashedPaint.strokeWidth = 4.5f * density
        dashedPaint.pathEffect = DashPathEffect(floatArrayOf(18f * density, 12f * density), tick * 14f)
        canvas.drawRoundRect(standBox, 36f * density, 36f * density, dashedPaint)

        // 顶部柔和报到卡片
        val title = if (readyRequiredCount >= 2) {
            "请两位小伙伴举起小手报到！（已加入 $readyJoinedCount / $readyRequiredCount）"
        } else {
            "请站到框里，举起一只小手报到！"
        }
        drawFloatingNoticeCard(
            canvas, density,
            title = title,
            subtitle = "举手半秒或挥挥手即刻锁定主角 · 或点选人物 / 点右下角「直接开始」",
            centerYRatio = cy / height.coerceAtLeast(1),
            cardHeightDp = 78f
        )

        // 为画面中每个人绘制报到进度环与身份签
        for (person in trackedPersons) {
            val headX = sx(person.headX)
            val headY = (sy(person.headY) - 46f * density).coerceIn(136f * density, height - 96f * density)
            if (person.isActive) {
                val pColor = playerColors[person.colorSlot.coerceIn(0, playerColors.lastIndex)]
                drawPlayerBadge(canvas, headX, headY, "✓ 玩家${person.colorSlot + 1} 已就位！", pColor, Color.WHITE, 1f, density)
            } else if (person.claimProgress > 0.02f) {
                drawPlayerBadge(canvas, headX, headY, "举手报到中…", DesignTokens.WARM_YELLOW, DesignTokens.INK_COCOA, 1f, density)
                strokePaint.color = DesignTokens.BRAND_GREEN
                strokePaint.strokeWidth = 5.5f * density
                val rr = 34f * density
                canvas.drawArc(
                    RectF(headX - rr, headY - rr, headX + rr, headY + rr),
                    -90f, 360f * person.claimProgress, false, strokePaint
                )
            } else {
                drawPlayerBadge(
                    canvas, headX, headY, "举手加入 · 或点我",
                    Color.parseColor("#DCFFFDF7"), DesignTokens.INK_COCOA, 0.96f, density
                )
            }
        }
    }

    private fun drawFloatingNoticeCard(
        canvas: Canvas,
        density: Float,
        title: String,
        subtitle: String,
        centerYRatio: Float = 0.48f,
        cardHeightDp: Float = 98f
    ) {
        val cardW = width * 0.58f
        val cardH = cardHeightDp * density
        val cy = height * centerYRatio
        val box = RectF((width - cardW) / 2f, cy - cardH / 2f, (width + cardW) / 2f, cy + cardH / 2f)
        fillPaint.color = Color.parseColor("#EBFFFDF7")
        canvas.drawRoundRect(box, 30f * density, 30f * density, fillPaint)
        strokePaint.color = DesignTokens.WARM_YELLOW
        strokePaint.strokeWidth = 3f * density
        canvas.drawRoundRect(box, 30f * density, 30f * density, strokePaint)

        val compact = cardHeightDp <= 82f
        textPaint.color = DesignTokens.INK_COCOA
        textPaint.textSize = (if (compact) 21f else 23f) * density
        canvas.drawText(title, width * 0.5f, cy - (if (compact) 7f else 6f) * density, textPaint)
        textPaint.color = DesignTokens.BRAND_GREEN
        textPaint.textSize = (if (compact) 14f else 15.5f) * density
        canvas.drawText(subtitle, width * 0.5f, cy + (if (compact) 20f else 25f) * density, textPaint)
    }

    private fun drawPlayerBadge(
        canvas: Canvas,
        cx: Float,
        cy: Float,
        label: String,
        bgColor: Int,
        fgColor: Int,
        alphaScale: Float,
        density: Float
    ) {
        textPaint.textSize = 14f * density
        val tw = textPaint.measureText(label)
        val padH = 14f * density
        val boxW = tw + padH * 2f
        val boxH = 28f * density
        val rect = RectF(cx - boxW / 2f, cy - boxH / 2f, cx + boxW / 2f, cy + boxH / 2f)
        fillPaint.color = bgColor
        fillPaint.alpha = (Color.alpha(bgColor) * alphaScale).toInt().coerceIn(0, 255)
        canvas.drawRoundRect(rect, boxH / 2f, boxH / 2f, fillPaint)
        strokePaint.color = Color.WHITE
        strokePaint.alpha = (210 * alphaScale).toInt()
        strokePaint.strokeWidth = 1.8f * density
        canvas.drawRoundRect(rect, boxH / 2f, boxH / 2f, strokePaint)
        textPaint.color = fgColor
        textPaint.alpha = (255 * alphaScale).toInt()
        canvas.drawText(label, cx, cy + 5f * density, textPaint)
        fillPaint.alpha = 255
        strokePaint.alpha = 255
        textPaint.alpha = 255
    }

    private fun drawWatercolorBubble(
        canvas: Canvas,
        b: FloatingBubble,
        cx: Float,
        cy: Float,
        r: Float,
        highlightTarget: Boolean,
        density: Float
    ) {
        if (highlightTarget) {
            strokePaint.color = Color.parseColor("#CCF4C059")
            strokePaint.strokeWidth = 6f * density
            canvas.drawCircle(cx, cy, r + 10f * density, strokePaint)
        }

        if (b.bitmap != null) {
            fillPaint.shader = RadialGradient(
                cx - r * 0.2f, cy - r * 0.25f, r * 1.15f,
                Color.parseColor("#FCFFFDF8"),
                Color.argb(232, Color.red(b.bgColor) / 5 + 205, Color.green(b.bgColor) / 5 + 202, Color.blue(b.bgColor) / 5 + 195),
                Shader.TileMode.CLAMP
            )
            canvas.drawCircle(cx, cy, r, fillPaint)
            fillPaint.shader = null

            canvas.save()
            clipPath.reset()
            clipPath.addCircle(cx, cy - r * 0.06f, r * 0.72f, Path.Direction.CW)
            canvas.clipPath(clipPath)
            val pad = r * 0.64f
            canvas.drawBitmap(b.bitmap, null, RectF(cx - pad, cy - pad - r * 0.06f, cx + pad, cy + pad - r * 0.06f), null)
            canvas.restore()

            val label = if (b.card.en.isNotBlank() && b.card.en.length <= 10) "${b.card.zh} · ${b.card.en}" else b.card.zh
            textPaint.color = DesignTokens.INK_COCOA
            var labelSize = 15.5f * density
            textPaint.textSize = labelSize
            var textW = textPaint.measureText(label)
            val maxTextW = r * 1.85f
            if (textW > maxTextW && textW > 0f) {
                labelSize = (labelSize * (maxTextW / textW)).coerceAtLeast(12.5f * density)
                textPaint.textSize = labelSize
                textW = textPaint.measureText(label)
            }
            val pillW = maxOf(r * 1.48f, textW + 22f * density)
            val pillH = 28f * density
            val pillTop = cy + r * 0.64f
            fillPaint.color = Color.parseColor("#F5FFFDF7")
            canvas.drawRoundRect(RectF(cx - pillW / 2f, pillTop, cx + pillW / 2f, pillTop + pillH), pillH / 2f, pillH / 2f, fillPaint)
            strokePaint.color = b.bgColor
            strokePaint.strokeWidth = 2f * density
            canvas.drawRoundRect(RectF(cx - pillW / 2f, pillTop, cx + pillW / 2f, pillTop + pillH), pillH / 2f, pillH / 2f, strokePaint)

            canvas.drawText(label, cx, pillTop + pillH * 0.72f, textPaint)
        } else {
            fillPaint.shader = RadialGradient(
                cx - r * 0.28f, cy - r * 0.28f, r * 1.2f,
                Color.argb(225, minOf(255, Color.red(b.bgColor) + 55), minOf(255, Color.green(b.bgColor) + 55), minOf(255, Color.blue(b.bgColor) + 55)),
                Color.argb(220, Color.red(b.bgColor), Color.green(b.bgColor), Color.blue(b.bgColor)),
                Shader.TileMode.CLAMP
            )
            canvas.drawCircle(cx, cy, r, fillPaint)
            fillPaint.shader = null
            textPaint.color = Color.WHITE
            textPaint.textSize = (if (b.card.badgeText != null) 38f else 26f) * density
            canvas.drawText(b.card.badgeText ?: b.card.zh, cx, cy + 10f * density, textPaint)
        }

        strokePaint.color = Color.argb(215, 255, 255, 255)
        strokePaint.strokeWidth = 3.2f * density
        canvas.drawCircle(cx, cy, r, strokePaint)

        strokePaint.color = Color.argb(190, 255, 255, 255)
        strokePaint.strokeWidth = 4.5f * density
        canvas.drawArc(
            RectF(cx - r * 0.76f, cy - r * 0.76f, cx + r * 0.76f, cy + r * 0.76f),
            205f, 52f, false, strokePaint
        )
    }

    private fun spawnPopCelebration(cx: Float, cy: Float, r: Float, baseColor: Int) {
        popRings.add(PopRing(cx, cy, r * 0.85f, Color.WHITE, 1f))
        popRings.add(PopRing(cx, cy, r * 0.65f, baseColor, 0.9f))
        val cols = intArrayOf(baseColor, DesignTokens.WARM_YELLOW, Color.WHITE, DesignTokens.BRAND_GREEN, DesignTokens.CORAL_PEACH)
        for (i in 0 until 24) {
            val ang = (i / 24.0) * PI * 2.0 + Random.nextDouble(-0.14, 0.14)
            val spd = Random.nextFloat() * 12f + 5f
            sparks.add(
                Spark(
                    x = cx, y = cy,
                    vx = (cos(ang) * spd).toFloat(),
                    vy = (sin(ang) * spd).toFloat() - 4f,
                    color = cols[i % cols.size],
                    life = 1f,
                    size = Random.nextFloat() * 8f + 7f
                )
            )
        }
    }
}
