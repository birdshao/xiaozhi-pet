package com.family.tuantuantv.library

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken

data class EncyclopediaCard(
    val id: String,
    val theme: String,
    val zh: String,
    val en: String,
    val imageAsset: String = "",
    val colorHex: String? = null,
    val badgeText: String? = null
)

class EncyclopediaCatalog(private val context: Context) {
    private val cards: List<EncyclopediaCard>
    private val bitmapCache = mutableMapOf<String, Bitmap>()

    init {
        cards = try {
            val json = context.assets.open("cards/cards_index.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
            val type = object : TypeToken<List<EncyclopediaCard>>() {}.type
            Gson().fromJson<List<EncyclopediaCard>>(json, type) ?: emptyList()
        } catch (_: Exception) {
            emptyList()
        }
    }

    fun cardsByTheme(theme: String): List<EncyclopediaCard> {
        val list = cards.filter { it.theme == theme }
        return if (list.isNotEmpty()) list else cards.filter { it.theme == "colors" }
    }

    fun availableThemes(): List<Pair<String, String>> = listOf(
        "animals" to "认识动物",
        "fruits" to "认识水果",
        "vehicles" to "交通工具",
        "colors" to "认识颜色",
        "numbers" to "快乐数数"
    )

    fun loadBitmap(card: EncyclopediaCard): Bitmap? {
        if (card.imageAsset.isBlank()) return null
        bitmapCache[card.imageAsset]?.let { return it }
        return try {
            context.assets.open(card.imageAsset).use { stream ->
                BitmapFactory.decodeStream(stream)
            }?.let { raw ->
                softenWhiteBackground(card.imageAsset, raw)
            }?.also { bmp ->
                bitmapCache[card.imageAsset] = bmp
            }
        } catch (_: Exception) {
            null
        }
    }

    /** V34.4 将不透明白底 cards 图片的近白背景柔化转为透明，消除动物泡泡内的白色方角边角 */
    private fun softenWhiteBackground(assetPath: String, raw: Bitmap): Bitmap {
        if (!assetPath.startsWith("cards/")) return raw
        return try {
            val w = raw.width
            val h = raw.height
            if (w <= 0 || h <= 0 || w * h > 1_000_000) return raw
            val px = IntArray(w * h)
            raw.getPixels(px, 0, w, 0, 0, w, h)
            var hasTransparent = false
            for (i in px.indices) {
                if ((px[i] ushr 24) < 200) {
                    hasTransparent = true
                    break
                }
            }
            if (hasTransparent) return raw
            for (i in px.indices) {
                val c = px[i]
                val r = (c shr 16) and 0xFF
                val g = (c shr 8) and 0xFF
                val b = c and 0xFF
                if (r > 240 && g > 240 && b > 240) {
                    px[i] = android.graphics.Color.TRANSPARENT
                }
            }
            Bitmap.createBitmap(px, w, h, Bitmap.Config.ARGB_8888)
        } catch (_: Exception) {
            raw
        }
    }
}
