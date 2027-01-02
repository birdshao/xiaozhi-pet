package com.family.tuantuantv

import com.family.tuantuantv.core.AgeTier
import com.family.tuantuantv.core.DayPhase
import com.family.tuantuantv.core.FoodItem
import com.family.tuantuantv.core.RhythmEngine
import com.family.tuantuantv.core.StickerId
import com.family.tuantuantv.core.Temperament
import com.family.tuantuantv.core.TuantuanStore
import com.family.tuantuantv.core.WardrobeSlot
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.LocalDate
import java.time.LocalTime

class TuantuanStoreTest {

    @Test
    fun temperamentTastesAndZeroPunishment() {
        val store = TuantuanStore(null)
        store.updateProfile(temperament = Temperament.CURIOUS)
        assertEquals(3, store.tasteHearts(FoodItem.APPLE))
        assertEquals(2, store.tasteHearts(FoodItem.CARROT))
        assertEquals(1, store.tasteHearts(FoodItem.FISH))

        store.updateProfile(temperament = Temperament.GENTLE)
        assertEquals(3, store.tasteHearts(FoodItem.MILK))
        assertEquals(2, store.tasteHearts(FoodItem.ONIGIRI))

        store.updateProfile(temperament = Temperament.LIVELY)
        assertEquals(3, store.tasteHearts(FoodItem.FISH))
        assertEquals(2, store.tasteHearts(FoodItem.COOKIE))
    }

    @Test
    fun wardrobeGuardPreventsWearingLockedItemsAndUnlocksAfterSticker() {
        val store = TuantuanStore(null)
        // 未喂食前未解锁 FIRST_FEED，不能戴小草帽 (HEAD, 1)
        assertFalse(store.toggleWear(WardrobeSlot.HEAD, 1))
        assertEquals(0, store.getWornSlot(WardrobeSlot.HEAD))

        val res = store.feed(FoodItem.MILK, nowMs = 1000L, today = LocalDate.of(2026, 12, 12))
        assertTrue(res.newlyUnlockedStickers.contains(StickerId.FIRST_FEED))
        assertTrue(store.toggleWear(WardrobeSlot.HEAD, 1))
        assertEquals(1, store.getWornSlot(WardrobeSlot.HEAD))
    }

    @Test
    fun bookTimestampsAndDailyDiaryAndGrowthStage() {
        val store = TuantuanStore(null)
        val day = LocalDate.of(2026, 12, 12)
        store.recordBookPage("b1", "小熊爱刷牙", pageIndex = 1, totalPages = 6, audioPosMs = 14500L)
        store.recordBookPage("b1", "小熊爱刷牙", pageIndex = 2, totalPages = 6, audioPosMs = 31200L)
        assertEquals(14500L, store.state.bookProgress["b1"]?.pageTimestampsMs?.get(1))
        assertEquals(31200L, store.state.bookProgress["b1"]?.pageTimestampsMs?.get(2))

        store.recordBookFinished("b1", "小熊爱刷牙", today = day)
        store.recordGameCompleted("animals", 10, today = day)
        store.feed(FoodItem.APPLE, today = day)

        val diary = store.composeDailyDiary(day)
        assertTrue(diary.contains("小熊爱刷牙"))
        assertTrue(diary.contains("苹果"))
        assertTrue(diary.contains("小墨水屏"))
        assertTrue(store.growthScore() > 0)
        assertEquals(DayPhase.MORNING, RhythmEngine.dayPhaseOf(LocalTime.of(8, 30)))
        assertEquals(DayPhase.NIGHT, RhythmEngine.dayPhaseOf(LocalTime.of(21, 0)))
        assertEquals(AgeTier.SPROUT, RhythmEngine.ageTierOf(2023, 12, day))
    }

    @Test
    fun exportAndImportMemoryRoundTripAndRejectsInvalidJson() {
        val src = TuantuanStore(null)
        val day = LocalDate.of(2026, 12, 12)
        src.updateProfile(childName = "圆圆", temperament = Temperament.LIVELY)
        src.feed(FoodItem.FISH, today = day)
        src.recordBookFinished("b99", "小熊宝宝", today = day)
        val backupJson = src.exportJson()

        val dst = TuantuanStore(null)
        assertTrue(dst.importJson(backupJson))
        assertEquals("圆圆", dst.state.childName)
        assertEquals(src.state.totalStars, dst.state.totalStars)
        assertEquals(1, dst.state.booksFinished)
        assertEquals(src.state.stickerBits, dst.state.stickerBits)
        assertTrue(dst.state.generation > src.state.generation)

        val starsBeforeBadImport = dst.state.totalStars
        assertFalse(dst.importJson("not valid json"))
        assertFalse(dst.importJson("{\"unrelated\": 123}"))
        assertEquals(starsBeforeBadImport, dst.state.totalStars)
    }

    @Test
    fun asyncCoalescedPersistIsNonBlockingAndFlushSyncDurablySaves() {
        val tmpFile = File.createTempFile("tuantuan_v11_perf_", ".json")
        tmpFile.delete()
        try {
            val store = TuantuanStore(tmpFile)
            val t0 = System.nanoTime()
            repeat(50) { i ->
                store.recordFlashcardExposure("card_$i", "animals", today = LocalDate.of(2026, 12, 12))
            }
            val elapsedMs = (System.nanoTime() - t0) / 1_000_000L
            // 50 次高频写入因合并异步落盘，主线程总耗时应极快（远低于同步写盘 50 次）
            assertTrue("50 rapid updates should stay fast (< 500ms), got ${elapsedMs}ms", elapsedMs < 500L)

            store.flushSync()
            assertTrue(tmpFile.exists() && tmpFile.length() > 100L)
            val reloaded = TuantuanStore(tmpFile)
            assertEquals(50, reloaded.state.totalFlashcardsPracticed)
            assertEquals(50, reloaded.state.cardMastery.size)
        } finally {
            tmpFile.delete()
        }
    }
}
