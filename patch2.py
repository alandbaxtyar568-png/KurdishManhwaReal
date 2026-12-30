#!/usr/bin/env python3
# patch2.py : Admin.kt (دەستکاری دەق + PDF بۆ ئەدمین)
# لە workflow دا دوای `python3 patch.py` بانگ دەکرێت. ئەگەر شوێنێک نەدۆزرایەوە هیچ شتێک ناگۆڕێت و تەنها ئاگادار دەکاتەوە.
import os

BASE = "app/src/main/java/com/kurdish/manhwareal"

ADMIN_KT = r'''package com.kurdish.manhwareal

import android.app.Activity
import kotlin.math.abs
import android.app.Dialog
import android.content.Context
import android.graphics.Matrix
import android.graphics.Path
import android.graphics.Picture
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.widget.FrameLayout
import android.widget.SeekBar
import android.widget.HorizontalScrollView
import android.widget.ScrollView
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import org.json.JSONArray
import org.json.JSONObject
import android.content.ContentValues
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.ColorDrawable
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.text.Layout
import android.text.StaticLayout
import android.text.TextPaint
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.webkit.CookieManager
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import java.io.BufferedOutputStream
import java.io.ByteArrayOutputStream
import java.util.Locale
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import java.io.File
import java.io.FileOutputStream

/**
 * تایبەتمەندییەکانی ئەدمین:
 *  - دەستکاری / سڕینەوەی دەقی وەرگێڕدراو لەسەر چاپتەر (دوای «هەموو چاپتەر»)
 *  - دروستکردنی PDF لە چاپتەری وەرگێڕدراو
 */
/** دەنگی سەر وێنە (SFX) دەستی لێ نادرێت: سڕینەوەی لەسەر وێنە پەڵە دروست دەکات. */
object Sfx {
    private val WORDS = setOf(
        "MUTTER", "MURMUR", "RUSTLE", "THUD", "WHOOSH", "SWOOSH", "CLATTER",
        "THWACK", "FLINCH", "SHUDDER", "TWITCH", "CHATTER"
    )

    fun isArt(b: com.google.mlkit.vision.text.Text.TextBlock): Boolean {
        val words = b.text.split(Regex("\\s+")).map { w -> w.filter { it.isLetter() }.uppercase() }.filter { it.isNotEmpty() }
        if (words.isEmpty() || words.size > 4) return false
        // هەموو وشەکان دەنگن (وەک MUTTER MUTTER)
        if (words.all { it in WORDS }) return true
        // نووسینی لار: قسەی ناو بالۆن ڕاستە، دەنگی سەر وێنە لارە
        val tilts = b.lines.mapNotNull { line ->
            val p = line.cornerPoints
            if (p == null || p.size < 2) null
            else Math.abs(Math.toDegrees(Math.atan2((p[1].y - p[0].y).toDouble(), (p[1].x - p[0].x).toDouble())))
        }
        return tilts.isNotEmpty() && tilts.all { it > 12.0 }
    }
}

/** سڕینەوەی تەنها پیتەکان لەسەر وێنە: دەوروبەرەکە وەک خۆی دەمێنێتەوە (ڕوون)، کونەکان لە وێنەکە خۆیەوە پڕدەکرێنەوە. */
object ArtFill {
    private const val P = 3

    fun build(bmp: Bitmap, box: Rect): FillResult? {
        return try {
            smooth(bmp, box) ?: textured(bmp, box) ?: none(box)
        } catch (e: Throwable) {
            none(box)
        }
    }

    // هیچ نەسڕێتەوە باشترە لەوەی وێنەکە تێکبچێت
    private fun none(box: Rect): FillResult =
        FillResult(Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888), Rect(box))

    private fun morph(a: IntArray, w: Int, h: Int, r: Int, max: Boolean): IntArray {
        fun pass(src: IntArray, horiz: Boolean): IntArray {
            val out = IntArray(w * h)
            for (y in 0 until h) for (x in 0 until w) {
                var v = if (max) 0 else 255
                val c = if (horiz) x else y
                val end = minOf((if (horiz) w else h) - 1, c + r)
                for (k in maxOf(0, c - r)..end) {
                    val s = src[if (horiz) y * w + k else k * w + x]
                    if (if (max) s > v else s < v) v = s
                }
                out[y * w + x] = v
            }
            return out
        }
        return pass(pass(a, true), false)
    }

    /**
     * پانێڵی ڕەش/تاریک: پیتەکانی دەرەوەی سنووری ML Kit ـیش (وەک "A" یان "OUT.") لادەبات.
     * تەنها کاتێک فراوان دەبێت کە دەوروبەرەکەی بە تەواوی یەک ڕەنگ بێت، و شتی گەورە (وێنە) هەرگیز ناسڕێتەوە.
     */
    fun dark(bmp: Bitmap, box: Rect): FillResult? {
        return try {
            darkFill(bmp, box)
        } catch (e: Throwable) {
            null
        }
    }

    private fun darkFill(bmp: Bitmap, box: Rect): FillResult? {
        val bh = box.height()
        for (f in floatArrayOf(2f, 1.4f, 1f, 0.7f, 0.45f, 0.2f, 0f)) {
            val gx = maxOf(8, (bh * f * 1.2f).toInt())
            val gy = maxOf(8, (bh * f).toInt())
            val l = maxOf(0, box.left - gx)
            val t = maxOf(0, box.top - gy)
            val r = minOf(bmp.width, box.right + gx)
            val b = minOf(bmp.height, box.bottom + gy)
            val w = r - l
            val h = b - t
            if (w < 8 || h < 8 || w * h > 1500000) continue
            val src = IntArray(w * h)
            bmp.getPixels(src, 0, w, l, t, w, h)
            val ring = IntArray(2 * w + 2 * h)
            var k = 0
            for (x in 0 until w) { ring[k++] = src[x]; ring[k++] = src[(h - 1) * w + x] }
            for (y in 0 until h) { ring[k++] = src[y * w]; ring[k++] = src[y * w + w - 1] }
            fun median(ch: (Int) -> Int): Int {
                val a = IntArray(ring.size) { ch(ring[it]) }
                a.sort()
                return a[a.size / 2]
            }
            val mr = median { Color.red(it) }
            val mg = median { Color.green(it) }
            val mb = median { Color.blue(it) }
            if ((mr + mg + mb) / 3 >= 50) return null
            fun diff(c: Int): Int = maxOf(abs(Color.red(c) - mr), abs(Color.green(c) - mg), abs(Color.blue(c) - mb))
            val same = ring.count { diff(it) <= 18 }
            if (same < ring.size * (if (f == 0f) 0.88f else 0.97f)) continue

            val ink = BooleanArray(w * h) { diff(src[it]) > 28 }
            val seen = BooleanArray(w * h)
            val queue = IntArray(w * h)
            val out = IntArray(w * h)
            val bg = Color.rgb(mr, mg, mb)
            val maxH = bh * 1.3f + 16f
            val maxW = maxOf(box.width() * 0.6f, bh * 1.6f)
            var x0 = w
            var y0 = h
            var x1 = -1
            var y1 = -1
            for (start in 0 until w * h) {
                if (!ink[start] || seen[start]) continue
                var head = 0
                var tail = 0
                queue[tail++] = start
                seen[start] = true
                var cl = w
                var ct = h
                var cr = 0
                var cb = 0
                while (head < tail) {
                    val p = queue[head++]
                    val x = p % w
                    val y = p / w
                    cl = minOf(cl, x); cr = maxOf(cr, x); ct = minOf(ct, y); cb = maxOf(cb, y)
                    for (yy in maxOf(0, y - 1)..minOf(h - 1, y + 1)) for (xx in maxOf(0, x - 1)..minOf(w - 1, x + 1)) {
                        val q = yy * w + xx
                        if (ink[q] && !seen[q]) { seen[q] = true; queue[tail++] = q }
                    }
                }
                if (cb - ct > maxH || cr - cl > maxW) continue // وێنە یان هێڵی پانێڵە
                for (i in 0 until tail) {
                    val x = queue[i] % w
                    val y = queue[i] / w
                    for (yy in maxOf(0, y - 6)..minOf(h - 1, y + 6)) for (xx in maxOf(0, x - 6)..minOf(w - 1, x + 6)) {
                        out[yy * w + xx] = bg
                    }
                }
                x0 = minOf(x0, maxOf(0, cl - 6)); y0 = minOf(y0, maxOf(0, ct - 6))
                x1 = maxOf(x1, minOf(w - 1, cr + 6)); y1 = maxOf(y1, minOf(h - 1, cb + 6))
            }
            if (x1 < 0) return null
            val cw = x1 - x0 + 1
            val ch = y1 - y0 + 1
            val crop = IntArray(cw * ch) { out[(it / cw + y0) * w + it % cw + x0] }
            return FillResult(
                Bitmap.createBitmap(crop, cw, ch, Bitmap.Config.ARGB_8888),
                Rect(l + x0, t + y0, l + x1 + 1, t + y1 + 1)
            )
        }
        return null
    }

    /** پشتەوەی ساف یان گرادیەنت (ڕەش، ئاسمان...): پیتە گەورە و ئەستوورەکانیش بە تەواوی لادەچن */
    private fun smooth(bmp: Bitmap, box: Rect): FillResult? {
        val l = maxOf(0, box.left - 8)
        val t = maxOf(0, box.top - 8)
        val r = minOf(bmp.width, box.right + 8)
        val b = minOf(bmp.height, box.bottom + 8)
        val w = r - l
        val h = b - t
        if (w < 8 || h < 8 || w * h > 1200000) return null
        val src = IntArray(w * h)
        bmp.getPixels(src, 0, w, l, t, w, h)
        fun diff(a: Int, c: Int): Int =
            maxOf(abs(Color.red(a) - Color.red(c)), abs(Color.green(a) - Color.green(c)), abs(Color.blue(a) - Color.blue(c)))
        val top = IntArray(w) { src[it] }
        val bot = IntArray(w) { src[(h - 1) * w + it] }
        val lef = IntArray(h) { src[it * w] }
        val rig = IntArray(h) { src[it * w + w - 1] }
        val edges = listOf(top, bot, lef, rig)
        var calm = 0
        var total = 0
        for (e in edges) for (i in 1 until e.size) {
            total++
            if (diff(e[i], e[i - 1]) < 14) calm++
        }
        if (calm < total * 0.93f) return null
        fun med(e: IntArray) = IntArray(e.size) { i ->
            val part = (maxOf(0, i - 3)..minOf(e.size - 1, i + 3)).map { e[it] }
            part.sortedBy { Color.red(it) + Color.green(it) + Color.blue(it) }[part.size / 2]
        }
        val mt = med(top)
        val mb = med(bot)
        val ml = med(lef)
        val mr = med(rig)
        val bg = IntArray(w * h)
        val ink = BooleanArray(w * h)
        for (y in 0 until h) {
            val ty = (y + 0.5f) / h
            for (x in 0 until w) {
                val tx = (x + 0.5f) / w
                fun mix(ch: (Int) -> Int): Int =
                    ((ch(mt[x]) * (1 - ty) + ch(mb[x]) * ty + ch(ml[y]) * (1 - tx) + ch(mr[y]) * tx) / 2).toInt().coerceIn(0, 255)
                val i = y * w + x
                bg[i] = Color.rgb(mix { Color.red(it) }, mix { Color.green(it) }, mix { Color.blue(it) })
                ink[i] = diff(src[i], bg[i]) > 28
            }
        }
        val out = IntArray(w * h)
        var found = 0
        for (y in 0 until h) for (x in 0 until w) {
            if (!ink[y * w + x]) continue
            found++
            for (yy in maxOf(0, y - 4)..minOf(h - 1, y + 4)) for (xx in maxOf(0, x - 4)..minOf(w - 1, x + 4)) {
                out[yy * w + xx] = bg[yy * w + xx]
            }
        }
        if (found == 0) return null
        return FillResult(Bitmap.createBitmap(out, w, h, Bitmap.Config.ARGB_8888), Rect(l, t, r, b))
    }

    /** وێنەی پڕ وردەکاری؛ ئەگەر ناوچەکە زۆر گەورە بوو بچووک دەکرێتەوە لەبری ئەوەی واز لێبهێنرێت */
    private fun textured(bmp: Bitmap, box: Rect): FillResult? {
        val m = (box.height() * 0.4f).toInt().coerceIn(24, 90)
        val area = (box.width() + 2 * m).toLong() * (box.height() + 2 * m)
        if (area <= 420000L) return work(bmp, box)
        val f = Math.sqrt(area / 400000.0).toFloat()
        val small = Bitmap.createScaledBitmap(bmp, (bmp.width / f).toInt(), (bmp.height / f).toInt(), true)
        val sbox = Rect((box.left / f).toInt(), (box.top / f).toInt(), (box.right / f).toInt(), (box.bottom / f).toInt())
        val res = work(small, sbox)
        small.recycle()
        if (res == null) return null
        val q = res.rect
        return FillResult(res.bmp, Rect((q.left * f).toInt(), (q.top * f).toInt(), (q.right * f).toInt(), (q.bottom * f).toInt()))
    }

    private fun work(bmp: Bitmap, box: Rect): FillResult? {
        val m = (box.height() * 0.4f).toInt().coerceIn(24, 90)
        val l = maxOf(0, box.left - m)
        val t = maxOf(0, box.top - m)
        val r = minOf(bmp.width, box.right + m)
        val b = minOf(bmp.height, box.bottom + m)
        val w = r - l
        val h = b - t
        if (w < 8 || h < 8 || w * h > 500000) return null
        val n = w * h
        val src = IntArray(n)
        bmp.getPixels(src, 0, w, l, t, w, h)
        val gray = IntArray(n) { (Color.red(src[it]) * 299 + Color.green(src[it]) * 587 + Color.blue(src[it]) * 114) / 1000 }
        val rad = maxOf(6, minOf(box.height() / 5, bmp.width / 32))
        val opened = morph(morph(gray, w, h, rad, false), w, h, rad, true)
        val closed = morph(morph(gray, w, h, rad, true), w, h, rad, false)

        // پیکسێلە باریک و جیاوازەکان، تەنها لە ناو سنووری دەقەکە
        val strong = BooleanArray(n)
        for (y in maxOf(0, box.top - t - 2) until minOf(h, box.bottom - t + 2)) {
            for (x in maxOf(0, box.left - l - 2) until minOf(w, box.right - l + 2)) {
                val i = y * w + x
                strong[i] = gray[i] - opened[i] > 60 || closed[i] - gray[i] > 60
            }
        }
        // دوو ڕەنگە سەرەکییەکە: ڕەنگی پیت و ڕەنگی لێوارەکەی
        val cnt = IntArray(216)
        val sum = Array(216) { LongArray(3) }
        for (i in 0 until n) if (strong[i]) {
            val c = src[i]
            val k = (Color.red(c) / 48) * 36 + (Color.green(c) / 48) * 6 + Color.blue(c) / 48
            cnt[k]++
            sum[k][0] += Color.red(c).toLong()
            sum[k][1] += Color.green(c).toLong()
            sum[k][2] += Color.blue(c).toLong()
        }
        val total = cnt.sum()
        val cols = ArrayList<IntArray>()
        for (k in (0 until 216).sortedByDescending { cnt[it] }) {
            if (cnt[k] == 0 || cols.size == 4 || (cols.size >= 2 && cnt[k] < total / 25)) break
            val c = IntArray(3) { (sum[k][it] / cnt[k]).toInt() }
            if (cols.all { o -> maxOf(abs(o[0] - c[0]), abs(o[1] - c[1]), abs(o[2] - c[2])) > 70 }) cols.add(c)
        }
        val core = BooleanArray(n)
        for (i in 0 until n) if (strong[i]) {
            val c = src[i]
            core[i] = cols.any { o -> maxOf(abs(o[0] - Color.red(c)), abs(o[1] - Color.green(c)), abs(o[2] - Color.blue(c))) < 60 }
        }
        val mask = BooleanArray(n)
        var x0 = w
        var y0 = h
        var x1 = -1
        var y1 = -1
        for (y in 0 until h) for (x in 0 until w) {
            if (!core[y * w + x]) continue
            for (yy in maxOf(0, y - 3)..minOf(h - 1, y + 3)) for (xx in maxOf(0, x - 3)..minOf(w - 1, x + 3)) {
                mask[yy * w + xx] = true
            }
            x0 = minOf(x0, x - 3); y0 = minOf(y0, y - 3)
            x1 = maxOf(x1, x + 3); y1 = maxOf(y1, y + 3)
        }
        if (x1 < 0) return null
        x0 = maxOf(0, x0); y0 = maxOf(0, y0); x1 = minOf(w - 1, x1); y1 = minOf(h - 1, y1)

        val img = FloatArray(n * 3)
        for (i in 0 until n) {
            img[3 * i] = Color.red(src[i]).toFloat()
            img[3 * i + 1] = Color.green(src[i]).toFloat()
            img[3 * i + 2] = Color.blue(src[i]).toFloat()
        }
        inpaint(img, mask, w, h)

        // تەنها پیکسێلە سڕاوەکان دەکێشرێن؛ ئەوانی تر ڕوونن
        val cw = x1 - x0 + 1
        val ch = y1 - y0 + 1
        val out = IntArray(cw * ch)
        for (y in 0 until ch) for (x in 0 until cw) {
            val i = (y + y0) * w + x + x0
            if (mask[i]) out[y * cw + x] = Color.rgb(
                img[3 * i].toInt().coerceIn(0, 255),
                img[3 * i + 1].toInt().coerceIn(0, 255),
                img[3 * i + 2].toInt().coerceIn(0, 255)
            )
        }
        val res = Bitmap.createBitmap(out, cw, ch, Bitmap.Config.ARGB_8888)
        return FillResult(res, Rect(l + x0, t + y0, l + x1 + 1, t + y1 + 1))
    }

    private class Rnd {
        private var s = 12345
        fun next(n: Int): Int {
            s = s xor (s shl 13)
            s = s xor (s ushr 17)
            s = s xor (s shl 5)
            return if (n > 0) (s ushr 1) % n else 0
        }
    }

    private fun dist(img: FloatArray, w: Int, h: Int, ax: Int, ay: Int, bx: Int, by: Int, best: Float): Float {
        var s = 0f
        var n = 0
        for (dy in -P..P) {
            val y = ay + dy
            if (y < 0 || y >= h) continue
            for (dx in -P..P) {
                val x = ax + dx
                if (x < 0 || x >= w) continue
                val a = 3 * (y * w + x)
                val b = 3 * ((by + dy) * w + bx + dx)
                val r = img[a] - img[b]
                val g = img[a + 1] - img[b + 1]
                val u = img[a + 2] - img[b + 2]
                s += r * r + g * g + u * u
                n++
            }
            if (s > best * 49f) return 1e18f
        }
        return s / maxOf(1, n)
    }

    /** پڕکردنەوە بە پارچەی هاوشێوەی هەمان وێنە (PatchMatch)، لە بچووکەوە بۆ گەورە */
    private fun inpaint(img: FloatArray, mask: BooleanArray, w: Int, h: Int) {
        if (w < 48 || h < 48) {
            diffuse(img, mask, w, h)
            refine(img, mask, w, h, 4)
            return
        }
        val hw = w / 2
        val hh = h / 2
        val small = FloatArray(hw * hh * 3)
        val sm = BooleanArray(hw * hh)
        for (y in 0 until hh) for (x in 0 until hw) {
            var holes = 0
            var n = 0
            val j = y * hw + x
            for (k in 0..3) {
                val i = (2 * y + k / 2) * w + 2 * x + k % 2
                if (mask[i]) {
                    holes++
                } else {
                    for (c in 0..2) small[3 * j + c] += img[3 * i + c]
                    n++
                }
            }
            sm[j] = holes >= 2
            if (n > 0) for (c in 0..2) small[3 * j + c] /= n.toFloat()
        }
        inpaint(small, sm, hw, hh)
        for (y in 0 until h) for (x in 0 until w) {
            val i = y * w + x
            if (!mask[i]) continue
            val j = minOf(y / 2, hh - 1) * hw + minOf(x / 2, hw - 1)
            for (c in 0..2) img[3 * i + c] = small[3 * j + c]
        }
        refine(img, mask, w, h, if (w * h > 20000) 2 else 4)
    }

    private fun diffuse(img: FloatArray, mask: BooleanArray, w: Int, h: Int) {
        val known = BooleanArray(w * h) { !mask[it] }
        for (pass in 0 until 300) {
            val next = known.copyOf()
            var any = false
            for (y in 0 until h) for (x in 0 until w) {
                val i = y * w + x
                if (known[i]) continue
                var a = 0f
                var b = 0f
                var c = 0f
                var n = 0
                for (yy in maxOf(0, y - 1)..minOf(h - 1, y + 1)) for (xx in maxOf(0, x - 1)..minOf(w - 1, x + 1)) {
                    val q = yy * w + xx
                    if (!known[q]) continue
                    a += img[3 * q]; b += img[3 * q + 1]; c += img[3 * q + 2]; n++
                }
                if (n > 0) {
                    img[3 * i] = a / n; img[3 * i + 1] = b / n; img[3 * i + 2] = c / n
                    next[i] = true
                    any = true
                }
            }
            next.copyInto(known)
            if (!any) break
        }
    }

    private fun refine(img: FloatArray, mask: BooleanArray, w: Int, h: Int, em: Int) {
        val n = w * h
        val valid = BooleanArray(n)
        val srcs = IntArray(n)
        var ns = 0
        for (y in P until h - P) for (x in P until w - P) {
            var ok = true
            var dy = -P
            while (ok && dy <= P) {
                for (dx in -P..P) if (mask[(y + dy) * w + x + dx]) { ok = false; break }
                dy++
            }
            if (ok) {
                valid[y * w + x] = true
                srcs[ns++] = y * w + x
            }
        }
        if (ns == 0) return
        val target = BooleanArray(n)
        for (y in 0 until h) for (x in 0 until w) if (mask[y * w + x]) {
            for (yy in maxOf(0, y - P)..minOf(h - 1, y + P)) for (xx in maxOf(0, x - P)..minOf(w - 1, x + P)) target[yy * w + xx] = true
        }
        val rnd = Rnd()
        val nn = IntArray(n)
        val nd = FloatArray(n)
        val acc = FloatArray(n * 3)
        val wt = FloatArray(n)
        for (i in 0 until n) if (target[i]) nn[i] = srcs[rnd.next(ns)]
        for (itn in 0 until em) {
            for (i in 0 until n) if (target[i]) nd[i] = dist(img, w, h, i % w, i / w, nn[i] % w, nn[i] / w, 1e16f)
            for (pass in 0 until 3) {
                val fwd = pass % 2 == 0
                val st = if (fwd) -1 else 1
                for (k in 0 until n) {
                    val i = if (fwd) k else n - 1 - k
                    if (!target[i]) continue
                    val x = i % w
                    val y = i / w
                    fun tryAt(s: Int) {
                        if (s < 0 || s >= n || !valid[s]) return
                        val d = dist(img, w, h, x, y, s % w, s / w, nd[i])
                        if (d < nd[i]) { nd[i] = d; nn[i] = s }
                    }
                    if (x + st >= 0 && x + st < w && target[i + st]) tryAt(nn[i + st] - st)
                    if (y + st >= 0 && y + st < h && target[i + st * w]) tryAt(nn[i + st * w] - st * w)
                    var rr = maxOf(w, h)
                    while (rr >= 1) {
                        val sx = nn[i] % w + rnd.next(2 * rr + 1) - rr
                        val sy = nn[i] / w + rnd.next(2 * rr + 1) - rr
                        if (sx >= 0 && sy >= 0 && sx < w && sy < h) tryAt(sy * w + sx)
                        rr /= 2
                    }
                }
            }
            acc.fill(0f)
            wt.fill(0f)
            for (i in 0 until n) if (target[i]) {
                val x = i % w
                val y = i / w
                val g = Math.exp(-nd[i] / (if (itn == em - 1) 250.0 else 2400.0)).toFloat() + 1e-12f
                for (dy in -P..P) for (dx in -P..P) {
                    val xx = x + dx
                    val yy = y + dy
                    if (xx < 0 || yy < 0 || xx >= w || yy >= h || !mask[yy * w + xx]) continue
                    val s = (nn[i] / w + dy) * w + nn[i] % w + dx
                    val q = yy * w + xx
                    for (c in 0..2) acc[3 * q + c] += g * img[3 * s + c]
                    wt[q] += g
                }
            }
            for (i in 0 until n) if (mask[i] && wt[i] > 0f) for (c in 0..2) img[3 * i + c] = acc[3 * i + c] / wt[i]
        }
    }
}

object Admin {
    @Volatile var editOn = false
    val imgs = ArrayList<Chapter.Img>()
    @Volatile var ratio = 1f
    @Volatile var ref = ""
    @Volatile var ua = ""

    private const val MATCH = ViewGroup.LayoutParams.MATCH_PARENT
    private const val WRAP = ViewGroup.LayoutParams.WRAP_CONTENT

    fun ok(): Boolean = BuildConfig.IS_ADMIN || Auth.admin || Auth.licAdmin

    private fun lum(c: Int): Int = (Color.red(c) * 299 + Color.green(c) * 587 + Color.blue(c) * 114) / 1000

    // ------------------------------------------------------------------ دەستکاری دەق

    /** کلیلی هەر نووسینێک: وێنەکە + دەقی ئینگلیزی + شوێنی لەسەر وێنەکە (0..100) */
    private fun editKey(ci: ChItem): Pair<String, Int>? {
        val r = ratio
        val cx = ci.px + ci.w / 2f
        val cy = ci.py + ci.h / 2f
        for (im in imgs) {
            val l = im.x * r
            val t = im.y * r
            val w = im.w * r
            val h = im.h * r
            if (w <= 0f || h <= 0f || cx < l || cx > l + w || cy < t || cy > t + h) continue
            // ئەو بەشەی لینک کە دوای ? دێت دەگۆڕێت (token)، بۆیە لای دەبەین
            return Pair(srcKey(im.src) + "\n" + ci.text + "\n", ((cy - t) / h * 100).toInt())
        }
        return null
    }

    private fun prefs(act: Activity) = act.getSharedPreferences("admin_edits", Activity.MODE_PRIVATE)

    private fun remember(act: Activity, ci: ChItem) {
        val k = editKey(ci) ?: return
        val ed = prefs(act).edit()
        for (d in -2..2) ed.remove(k.first + (k.second + d))
        ed.putString(k.first + k.second, ci.tr ?: "").apply()
    }

    /** گۆڕانکاریی پێشووی ئەدمین دەگەڕێنێتەوە */
    private fun restore(act: Activity, ci: ChItem): Boolean {
        if (!ok()) return false
        val k = editKey(ci) ?: return false
        val sp = prefs(act)
        for (d in intArrayOf(0, -1, 1, -2, 2)) {
            val t = sp.getString(k.first + (k.second + d), null) ?: continue
            ci.locked = true
            ci.gem = true
            ci.tr = t
            return true
        }
        return false
    }

    fun restoreAll(act: Activity, items: List<ChItem>) {
        for (ci in items) restore(act, ci)
    }

    fun hook(act: Activity, v: View, ci: ChItem, onDone: () -> Unit) {
        v.post {
            if (ok() && findOver(act, ci) != null) v.visibility = View.INVISIBLE
            if (ok()) {
                val k = findScale(act, ci)
                if (k != 1f) applyScale(v, ci, k)
            }
            if (ok() && restore(act, ci)) {
                if (v is TextView) v.text = ci.tr
                onDone()
            }
        }
        if (!editOn || !ok()) {
            v.setOnClickListener(null)
            v.isClickable = false
            return
        }
        v.setOnClickListener { edit(act, ci, onDone) }
    }

    // ---------------- قەبارەی نووسین (ئەدمین) ----------------

    private fun sizePrefs(act: Activity) = act.getSharedPreferences("admin_size", Activity.MODE_PRIVATE)

    private fun findScale(act: Activity, ci: ChItem): Float {
        val k = editKey(ci) ?: return 1f
        val sp = sizePrefs(act)
        for (d in intArrayOf(0, -1, 1, -2, 2)) {
            val key = k.first + (k.second + d)
            if (sp.contains(key)) return sp.getFloat(key, 1f)
        }
        return 1f
    }

    private fun saveScale(act: Activity, ci: ChItem, v: Float) {
        val k = editKey(ci) ?: return
        val ed = sizePrefs(act).edit()
        for (d in -2..2) ed.remove(k.first + (k.second + d))
        if (v != 1f) ed.putFloat(k.first + k.second, v)
        ed.apply()
    }

    /** دەقەکە گەورە/بچووک دەکات بەبێ ئەوەی شوێنی پاککردنەوەکە بجووڵێت */
    private fun applyScale(v: View, ci: ChItem, k: Float) {
        val tv = v as? TextView ?: return
        val lp = tv.layoutParams as? FrameLayout.LayoutParams ?: return
        val ins = ci.inset ?: intArrayOf(0, 0, 0, 0)
        val hasFill = ci.fill != null
        val base = if (hasFill) ins else intArrayOf(6, 3, 6, 3)
        val areaW = (ci.w - base[0] - base[2]).coerceAtLeast(1)
        val areaH = (ci.h - base[1] - base[3]).coerceAtLeast(1)
        val dx = if (k > 1f) (areaW * (k - 1f) / 2f).toInt() else 0
        val dy = if (k > 1f) (areaH * (k - 1f) / 2f).toInt() else 0
        val sx = if (k < 1f) (areaW * (1f - k) / 2f).toInt() else 0
        val sy = if (k < 1f) (areaH * (1f - k) / 2f).toInt() else 0
        lp.width = ci.w + 2 * dx
        lp.height = ci.h + 2 * dy
        lp.leftMargin = -dx
        lp.topMargin = -dy
        tv.layoutParams = lp
        tv.setAutoSizeTextTypeUniformWithConfiguration(4, 90, 1, android.util.TypedValue.COMPLEX_UNIT_SP)
        val fill = ci.fill
        if (fill != null) {
            val bd = android.graphics.drawable.BitmapDrawable(tv.resources, fill)
            bd.setFilterBitmap(true)
            tv.background = android.graphics.drawable.InsetDrawable(bd, ins[0] + dx, ins[1] + dy, ins[2] + dx, ins[3] + dy)
        }
        tv.setPadding(base[0] + sx, base[1] + sy, base[2] + sx, base[3] + sy)
    }

    private fun apply(ci: ChItem, t: String) {
        ci.locked = true
        ci.gem = true
        val s = if (t.isEmpty()) " " else t
        ci.tr = s
        ci.view?.text = s
    }

    private fun edit(act: Activity, ci: ChItem, onDone: () -> Unit) {
        val dlg = AlertDialog.Builder(act).create()
        val col = LinearLayout(act)
        col.orientation = LinearLayout.VERTICAL
        col.layoutDirection = View.LAYOUT_DIRECTION_RTL
        col.setPadding(Ui.dp(act, 18), Ui.dp(act, 18), Ui.dp(act, 18), Ui.dp(act, 18))
        col.background = Ui.round(act, Ui.SURFACE, 22)
        col.addView(Ui.tv(act, "✏️ دەستکاری دەق", 18f, Ui.TEXT, true))

        val en = Ui.tv(act, ci.text, 12f, Ui.MUTED)
        en.textDirection = View.TEXT_DIRECTION_LTR
        en.setPadding(0, Ui.dp(act, 6), 0, Ui.dp(act, 8))
        col.addView(en)

        val et = Ui.edit(act, "دەقی کوردی")
        et.setText((ci.tr ?: "").trim())
        et.minLines = 3
        et.gravity = Gravity.TOP
        col.addView(et, LinearLayout.LayoutParams(MATCH, WRAP))

        fun row(a: TextView, b: TextView) {
            val r = LinearLayout(act)
            r.orientation = LinearLayout.HORIZONTAL
            r.setPadding(0, Ui.dp(act, 10), 0, 0)
            val l1 = LinearLayout.LayoutParams(0, WRAP, 1f)
            l1.marginEnd = Ui.dp(act, 8)
            r.addView(a, l1)
            r.addView(b, LinearLayout.LayoutParams(0, WRAP, 1f))
            col.addView(r, LinearLayout.LayoutParams(MATCH, WRAP))
        }

        var scale = findScale(act, ci)
        val label = Ui.tv(act, "", 14f, Ui.TEXT, true)
        label.gravity = Gravity.CENTER
        fun show() { label.text = "قەبارەی نووسین: " + Math.round(scale * 100) + "%" }
        show()
        label.setPadding(0, Ui.dp(act, 10), 0, 0)
        col.addView(label, LinearLayout.LayoutParams(MATCH, WRAP))
        row(
            Ui.button(act, "➕ گەورەتر", false) { scale = (Math.round(scale * 10) + 1).coerceAtMost(25) / 10f; show() },
            Ui.button(act, "➖ بچووکتر", false) { scale = (Math.round(scale * 10) - 1).coerceAtLeast(4) / 10f; show() }
        )

        val save = Ui.button(act, "پاشەکەوت", true) {
            saveScale(act, ci, scale)
            ci.view?.let { applyScale(it, ci, scale) }
            apply(ci, et.text.toString().trim())
            remember(act, ci)
            dlg.dismiss()
            onDone()
        }
        val cancel = Ui.button(act, "پاشگەزبوونەوە", false) { dlg.dismiss() }
        row(save, cancel)

        val clear = Ui.button(act, "🧹 سڕینەوەی دەق", false) {
            apply(ci, "")
            remember(act, ci)
            dlg.dismiss()
            onDone()
        }
        val orig = Ui.button(act, "↩ ئینگلیزی", false) {
            ci.locked = true
            ci.gem = true
            ci.tr = ""
            remember(act, ci)
            dlg.dismiss()
            onDone()
        }
        row(clear, orig)

        dlg.setView(col)
        dlg.show()
        dlg.window?.setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
        dlg.window?.setLayout((act.resources.displayMetrics.widthPixels * 0.94).toInt(), WRAP)
    }

    // ------------------------------------------------------------------ ستۆدیۆی لاپەڕە: سپیکردنەوە، سڕەرەوە، نووسین

    /** هەموو ژمارەکان بەپێی پانی وێنەکەن. color = 0 واتە سڕەرەوە */
    private class Stroke(val color: Int, val size: Float, val pts: ArrayList<Float>)

    /** نووسینێک کە ئەدمین خۆی زیادی کردووە */
    private data class Note(val x: Float, val y: Float, val text: String, val font: String, val size: Float, val color: Int)

    /** جێگرەوەی وەرگێڕانی کۆن (کۆنەکە لە ci.tr دا دەمێنێتەوە). hide = بە تەواوی بشارەوە */
    private data class Over(val hide: Boolean, val text: String, val font: String)

    private class Page(val strokes: ArrayList<Stroke>, val notes: ArrayList<Note>)

    private val pageCache = HashMap<String, Page>()
    private val fontCache = HashMap<String, Typeface?>()
    private var paintBox: ViewGroup? = null

    private val FONTS = listOf(
        "kfont" to "کوفی", "knaskh" to "نەسخ", "kvazir" to "وەزیر",
        "kruqaa" to "ڕوقعە", "kreem" to "ڕیم", "kmarhey" to "کۆمیک"
    )

    private fun font(act: Activity, id: String): Typeface {
        if (!fontCache.containsKey(id)) {
            fontCache[id] = try { Typeface.createFromAsset(act.assets, id + ".ttf") } catch (e: Throwable) { null }
        }
        return fontCache[id] ?: Fonts.get(act)
    }

    private fun fontList(act: Activity): List<Pair<String, String>> {
        for (f in FONTS) font(act, f.first)
        return FONTS.filter { fontCache[it.first] != null }
    }

    private fun srcKey(src: String): String {
        val path = src.substringBefore('?')
        return if (Regex("(?i)\\.(jpe?g|png|webp|gif|avif)$").containsMatchIn(path)) path else src
    }

    private fun paintPrefs(act: Activity) = act.getSharedPreferences("admin_paint", Activity.MODE_PRIVATE)
    private fun overPrefs(act: Activity) = act.getSharedPreferences("admin_over", Activity.MODE_PRIVATE)

    private fun loadPage(act: Activity, src: String): Page {
        val key = srcKey(src)
        pageCache[key]?.let { return it }
        val strokes = ArrayList<Stroke>()
        val notes = ArrayList<Note>()
        try {
            val arr = JSONArray(paintPrefs(act).getString(key, "[]"))
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                val a = o.getJSONArray("p")
                val pts = ArrayList<Float>()
                for (k in 0 until a.length()) pts.add(a.getDouble(k).toFloat())
                strokes.add(Stroke(o.getInt("c"), o.getDouble("s").toFloat(), pts))
            }
            val na = JSONArray(paintPrefs(act).getString("t:" + key, "[]"))
            for (i in 0 until na.length()) {
                val o = na.getJSONObject(i)
                notes.add(
                    Note(
                        o.getDouble("x").toFloat(), o.getDouble("y").toFloat(), o.getString("t"),
                        o.getString("f"), o.getDouble("s").toFloat(), o.getInt("c")
                    )
                )
            }
        } catch (e: Exception) {
        }
        val page = Page(strokes, notes)
        pageCache[key] = page
        return page
    }

    private fun savePage(act: Activity, src: String, strokes: List<Stroke>, notes: List<Note>) {
        val key = srcKey(src)
        val arr = JSONArray()
        for (st in strokes) {
            val a = JSONArray()
            for (v in st.pts) a.put(v.toDouble())
            arr.put(JSONObject().put("c", st.color).put("s", st.size.toDouble()).put("p", a))
        }
        val na = JSONArray()
        for (n in notes) {
            na.put(
                JSONObject().put("x", n.x.toDouble()).put("y", n.y.toDouble()).put("t", n.text)
                    .put("f", n.font).put("s", n.size.toDouble()).put("c", n.color)
            )
        }
        paintPrefs(act).edit().putString(key, arr.toString()).putString("t:" + key, na.toString()).apply()
        pageCache.remove(key)
    }

    private fun findOver(act: Activity, ci: ChItem): Over? {
        val sp = overPrefs(act)
        if (sp.all.isEmpty()) return null
        val k = editKey(ci) ?: return null
        for (d in intArrayOf(0, -1, 1, -2, 2)) {
            val s = sp.getString(k.first + (k.second + d), null) ?: continue
            return try {
                val o = JSONObject(s)
                Over(o.getBoolean("h"), o.getString("t"), o.getString("f"))
            } catch (e: Exception) {
                null
            }
        }
        return null
    }

    private fun saveOver(act: Activity, ci: ChItem, ov: Over?) {
        val k = editKey(ci) ?: return
        val ed = overPrefs(act).edit()
        for (d in -2..2) ed.remove(k.first + (k.second + d))
        if (ov != null) {
            ed.putString(k.first + k.second, JSONObject().put("h", ov.hide).put("t", ov.text).put("f", ov.font).toString())
        }
        ed.apply()
    }

    private fun drawStrokes(c: Canvas, list: List<Stroke>, width: Float) {
        if (list.isEmpty()) return
        val p = Paint(Paint.ANTI_ALIAS_FLAG)
        p.strokeCap = Paint.Cap.ROUND
        p.strokeJoin = Paint.Join.ROUND
        val erase = PorterDuffXfermode(PorterDuff.Mode.CLEAR)
        // چینێکی جیا، تا سڕەرەوە تەنها سپیکردنەوە بسڕێتەوە نەک وێنەکە
        val layer = c.saveLayer(null, null)
        for (st in list) {
            if (st.pts.size < 2) continue
            if (st.size < 0f) {
                p.xfermode = null
                p.color = st.color
                p.style = Paint.Style.FILL
                var k = 0
                while (k + 2 < st.pts.size) {
                    val y = st.pts[k + 2] * width
                    c.drawRect(st.pts[k] * width, y, st.pts[k + 1] * width, y - st.size * width * 1.5f, p)
                    k += 3
                }
                continue
            }
            p.xfermode = if (st.color == 0) erase else null
            p.color = if (st.color == 0) Color.BLACK else st.color
            val w = st.size * width
            if (st.pts.size == 2) {
                p.style = Paint.Style.FILL
                c.drawCircle(st.pts[0] * width, st.pts[1] * width, w / 2f, p)
                continue
            }
            p.style = Paint.Style.STROKE
            p.strokeWidth = w
            val path = Path()
            path.moveTo(st.pts[0] * width, st.pts[1] * width)
            var i = 2
            while (i + 1 < st.pts.size) {
                path.lineTo(st.pts[i] * width, st.pts[i + 1] * width)
                i += 2
            }
            c.drawPath(path, p)
        }
        c.restoreToCount(layer)
    }

    private fun noteLayout(act: Activity, n: Note, width: Float): StaticLayout {
        val tp = TextPaint(Paint.ANTI_ALIAS_FLAG)
        tp.typeface = font(act, n.font)
        try { tp.setFontVariationSettings("'wght' 700") } catch (e: Throwable) { }
        tp.textSize = maxOf(1f, n.size * width)
        var widest = 1f
        for (line in n.text.split("\n")) widest = maxOf(widest, tp.measureText(line))
        val w = minOf(widest + tp.textSize * 0.4f, width * 0.96f).toInt().coerceAtLeast(1)
        return StaticLayout.Builder.obtain(n.text, 0, n.text.length, tp, w)
            .setAlignment(Layout.Alignment.ALIGN_CENTER)
            .setIncludePad(false)
            .build()
    }

    private fun noteBounds(act: Activity, n: Note, width: Float): RectF {
        val lay = noteLayout(act, n, width)
        val cx = n.x * width
        val cy = n.y * width
        return RectF(cx - lay.width / 2f, cy - lay.height / 2f, cx + lay.width / 2f, cy + lay.height / 2f)
    }

    private fun drawNotes(act: Activity, c: Canvas, notes: List<Note>, width: Float) {
        for (n in notes) {
            val lay = noteLayout(act, n, width)
            val tp = lay.paint
            c.save()
            c.translate(n.x * width - lay.width / 2f, n.y * width - lay.height / 2f)
            // چوارچێوەی دەق بۆ ئەوەی لەسەر هەر ڕەنگێک بخوێنرێتەوە
            tp.style = Paint.Style.STROKE
            tp.strokeWidth = tp.textSize * 0.14f
            tp.color = if (lum(n.color) > 140) Color.BLACK else Color.WHITE
            lay.draw(c)
            tp.style = Paint.Style.FILL
            tp.color = n.color
            lay.draw(c)
            c.restore()
        }
    }

    /** چینی سپیکردنەوە لەسەر لاپەڕەی وێب (لەژێر نووسینە کوردییەکان) */
    private class PaintLayer(ctx: Context, val key: String) : View(ctx) {
        var list: List<Stroke> = emptyList()
        override fun onDraw(canvas: Canvas) {
            drawStrokes(canvas, list, width.toFloat())
        }
    }

    /** چینی سەرەوە: وەرگێڕانی تایبەتی ئەدمین + نووسینە زیادکراوەکان */
    private class TopLayer(val act: Activity, val key: String) : View(act) {
        var img: Chapter.Img? = null
        var items: List<ChItem> = emptyList()
        var notes: List<Note> = emptyList()
        override fun onDraw(canvas: Canvas) {
            val im = img ?: return
            val over = HashMap<ChItem, Over>()
            for (ci in items) findOver(act, ci)?.let { over[ci] = it }
            drawItems(act, canvas, width, im, ratio, items, over, false)
            drawNotes(act, canvas, notes, width.toFloat())
        }
    }

    fun syncPaint(act: Activity, box: ViewGroup, sx: Int, sy: Int, items: List<ChItem>) {
        paintBox = box
        val paints = HashMap<String, PaintLayer>()
        val tops = HashMap<String, TopLayer>()
        for (i in box.childCount - 1 downTo 0) {
            val v = box.getChildAt(i)
            if (v is PaintLayer) paints[v.key] = v
            if (v is TopLayer) tops[v.key] = v
        }
        if (!ok()) {
            for (v in paints.values) box.removeView(v)
            for (v in tops.values) box.removeView(v)
            return
        }
        val r = ratio
        val hasOver = overPrefs(act).all.isNotEmpty()
        if (hasOver) {
            for (ci in items) {
                val v = ci.view ?: continue
                v.visibility = if (findOver(act, ci) != null) View.INVISIBLE else View.VISIBLE
            }
        }
        for (im in imgs) {
            val key = srcKey(im.src)
            val page = loadPage(act, im.src)
            val w = (im.w * r).toInt()
            val h = (im.h * r).toInt()
            if (page.strokes.isNotEmpty()) {
                var v = paints[key]
                if (v == null) {
                    v = PaintLayer(act, key)
                    box.addView(v, 0, FrameLayout.LayoutParams(w, h, Gravity.TOP or Gravity.LEFT))
                    paints[key] = v
                }
                v.list = page.strokes
                v.translationX = im.x * r - sx
                v.translationY = im.y * r - sy
            }
            if (page.notes.isNotEmpty() || hasOver) {
                var t = tops[key]
                if (t == null) {
                    t = TopLayer(act, key)
                    t.translationZ = 10f
                    box.addView(t, FrameLayout.LayoutParams(w, h, Gravity.TOP or Gravity.LEFT))
                    tops[key] = t
                }
                t.img = im
                t.items = items
                t.notes = page.notes
                t.translationX = im.x * r - sx
                t.translationY = im.y * r - sy
                t.invalidate()
            }
        }
    }

    private const val BRUSH = 0
    private const val ERASE = 1
    private const val TEXT = 2
    private const val PICK = 3
    private const val BUBBLE = 4
    private const val LINE = 5

    private class State(val strokes: List<Stroke>, val notes: List<Note>, val over: Map<ChItem, Over>)

    /** یەک پەنجە = ئامرازەکە ، دوو پەنجە = گەورەکردن و جووڵاندن */
    private class Board(
        val act: Activity, val bmp: Bitmap, val img: Chapter.Img, val items: List<ChItem>, private val startY: Float
    ) : View(act) {
        val strokes = ArrayList<Stroke>(loadPage(act, img.src).strokes)
        val notes = ArrayList<Note>(loadPage(act, img.src).notes)
        val over = HashMap<ChItem, Over>()
        private val history = ArrayList<State>()
        var tool = BRUSH
        var color = Color.WHITE
        var sizePx = 40f
        var onPicked: (Int) -> Unit = {}
        var onItem: (ChItem) -> Unit = {}
        var onNote: (Int, Float, Float) -> Unit = { _, _, _ -> }
        private var itemsPic = Picture()
        private val m = Matrix()
        private val inv = Matrix()
        private var cur: Stroke? = null
        private var multi = false
        private var lastX = 0f
        private var lastY = 0f
        private var downX = 0f
        private var downY = 0f
        private var drag = -1
        private var moved = false
        private val bp = Paint(Paint.FILTER_BITMAP_FLAG)
        private val zoom = ScaleGestureDetector(act, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
            override fun onScale(d: ScaleGestureDetector): Boolean {
                m.postScale(d.scaleFactor, d.scaleFactor, d.focusX, d.focusY)
                invalidate()
                return true
            }
        })

        init {
            for (ci in items) findOver(act, ci)?.let { over[ci] = it }
            refresh()
        }

        fun refresh() {
            val p = Picture()
            drawItems(act, p.beginRecording(bmp.width, bmp.height), bmp.width, img, ratio, items, over, true)
            p.endRecording()
            itemsPic = p
            invalidate()
        }

        fun remember() {
            history.add(State(ArrayList(strokes), ArrayList(notes), HashMap(over)))
            if (history.size > 60) history.removeAt(0)
        }

        fun undo() {
            if (history.isEmpty()) return
            val s = history.removeAt(history.size - 1)
            strokes.clear(); strokes.addAll(s.strokes)
            notes.clear(); notes.addAll(s.notes)
            over.clear(); over.putAll(s.over)
            refresh()
        }

        fun save() {
            savePage(act, img.src, strokes, notes)
            val s = bmp.width / (img.w * ratio)
            for (ci in items) if (itemRect(ci, s) != null) saveOver(act, ci, over[ci])
        }

        private fun itemRect(ci: ChItem, s: Float): RectF? {
            val r = ratio
            val cx = ci.px + ci.w / 2f
            val cy = ci.py + ci.h / 2f
            val l0 = img.x * r
            val t0 = img.y * r
            if (cx < l0 || cx > l0 + img.w * r || cy < t0 || cy > t0 + img.h * r) return null
            return RectF((ci.px - l0) * s, (ci.py - t0) * s, (ci.px - l0 + ci.w) * s, (ci.py - t0 + ci.h) * s)
        }

        override fun onSizeChanged(w: Int, h: Int, ow: Int, oh: Int) {
            if (ow > 0) return // کیبۆرد زووم و شوێنەکە تێکنەدات
            val s = w.toFloat() / bmp.width
            m.setScale(s, s)
            val top = (h / 2f - startY * bmp.height * s).coerceIn(minOf(0f, h - bmp.height * s), 0f)
            m.postTranslate(0f, top)
        }

        override fun onDraw(canvas: Canvas) {
            canvas.save()
            canvas.concat(m)
            canvas.drawBitmap(bmp, 0f, 0f, bp)
            drawStrokes(canvas, strokes, bmp.width.toFloat())
            canvas.drawPicture(itemsPic)
            drawNotes(act, canvas, notes, bmp.width.toFloat())
            canvas.restore()
        }

        /** بڵق یان دێڕێک بە یەک دەستلێدان دەسڕێتەوە، وەرگێڕانە کوردییەکەشی دەشارێتەوە */
        private fun wipeAt(x: Int, y: Int, line: Boolean) {
            val s = bmp.width / (img.w * ratio)
            val tapped = items.filter { itemRect(it, s)?.contains(x.toFloat(), y.toFloat()) == true }
            val result = try { wipeText(bmp, x, y, line) } catch (e: OutOfMemoryError) { null }
            val hide = ArrayList<ChItem>(tapped)
            if (result != null && !line) {
                for (ci in items) {
                    val rc = itemRect(ci, s) ?: continue
                    val ix = rc.centerX().toInt()
                    val iy = rc.centerY().toInt() - result.top
                    val j = iy * bmp.width + ix
                    if (ix in 0 until bmp.width && iy >= 0 && j < result.inside.size && result.inside[j].toInt() != 0) hide.add(ci)
                }
            }
            if (hide.isEmpty() && (result == null || result.strokes.isEmpty())) {
                Toast.makeText(act, "نووسین نەدۆزرایەوە. دەست لە ناو بڵقەکە بدە، یان فڵچە بەکاربێنە", Toast.LENGTH_SHORT).show()
                return
            }
            remember()
            if (result != null) strokes.addAll(result.strokes)
            for (ci in hide) over[ci] = Over(true, "", "kfont")
            refresh()
        }

        private fun toImage(x: Float, y: Float): FloatArray {
            m.invert(inv)
            val a = floatArrayOf(x, y)
            inv.mapPoints(a)
            return a
        }

        private fun center(e: MotionEvent, skip: Int): FloatArray {
            var x = 0f
            var y = 0f
            var n = 0
            for (i in 0 until e.pointerCount) {
                if (i == skip) continue
                x += e.getX(i)
                y += e.getY(i)
                n++
            }
            return floatArrayOf(x / maxOf(1, n), y / maxOf(1, n))
        }

        override fun onTouchEvent(e: MotionEvent): Boolean {
            zoom.onTouchEvent(e)
            val w = bmp.width.toFloat()
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    multi = false
                    moved = false
                    drag = -1
                    downX = e.x
                    downY = e.y
                    val a = toImage(e.x, e.y)
                    if (tool == BRUSH || tool == ERASE) {
                        // قەبارەی فڵچە لەسەر شاشە جێگیرە، کە گەورەی بکەیت ورد دەبێتەوە
                        val values = FloatArray(9)
                        m.getValues(values)
                        remember()
                        val st = Stroke(if (tool == ERASE) 0 else color, sizePx / values[Matrix.MSCALE_X] / w, arrayListOf(a[0] / w, a[1] / w))
                        strokes.add(st)
                        cur = st
                    } else if (tool == TEXT) {
                        drag = notes.indexOfLast { noteBounds(act, it, w).contains(a[0], a[1]) }
                    }
                }
                MotionEvent.ACTION_POINTER_DOWN -> {
                    val st = cur
                    if (st != null) {
                        strokes.remove(st)
                        history.removeAt(history.size - 1)
                        cur = null
                    }
                    drag = -1
                    multi = true
                    val f = center(e, -1)
                    lastX = f[0]
                    lastY = f[1]
                }
                MotionEvent.ACTION_POINTER_UP -> {
                    val f = center(e, e.actionIndex)
                    lastX = f[0]
                    lastY = f[1]
                }
                MotionEvent.ACTION_MOVE -> {
                    val far = Math.hypot((e.x - downX).toDouble(), (e.y - downY).toDouble()) > Ui.dp(act, 8)
                    if (multi) {
                        if (e.pointerCount > 1) {
                            val f = center(e, -1)
                            m.postTranslate(f[0] - lastX, f[1] - lastY)
                            lastX = f[0]
                            lastY = f[1]
                        }
                    } else if (cur != null) {
                        val a = toImage(e.x, e.y)
                        cur?.pts?.add(a[0] / w)
                        cur?.pts?.add(a[1] / w)
                    } else if (tool == TEXT && (far || moved)) {
                        if (drag >= 0) {
                            if (!moved) remember()
                            val a = toImage(e.x, e.y)
                            notes[drag] = notes[drag].copy(x = a[0] / w, y = a[1] / w)
                        }
                        moved = true
                    }
                }
                MotionEvent.ACTION_UP -> {
                    cur = null
                    val a = toImage(e.x, e.y)
                    if (!multi && !moved) {
                        if (tool == BUBBLE || tool == LINE) {
                            wipeAt(a[0].toInt(), a[1].toInt(), tool == LINE)
                        } else if (tool == PICK) {
                            val x = a[0].toInt()
                            val y = a[1].toInt()
                            if (x >= 0 && y >= 0 && x < bmp.width && y < bmp.height) {
                                color = bmp.getPixel(x, y)
                                tool = BRUSH
                                onPicked(color)
                            }
                        } else if (tool == TEXT) {
                            val s = bmp.width / (img.w * ratio)
                            val hit = items.lastOrNull { itemRect(it, s)?.contains(a[0], a[1]) == true && (!it.tr.isNullOrEmpty() || over[it] != null) }
                            if (drag >= 0) onNote(drag, 0f, 0f) else if (hit != null) onItem(hit) else onNote(-1, a[0] / w, a[1] / w)
                        }
                    }
                }
                MotionEvent.ACTION_CANCEL -> cur = null
            }
            invalidate()
            return true
        }
    }

    // ------------------------------------------------------------------ سڕینەوە بە یەک دەستلێدان

    private fun diff(a: Int, b: Int): Int = maxOf(
        Math.abs((a shr 16 and 255) - (b shr 16 and 255)),
        Math.abs((a shr 8 and 255) - (b shr 8 and 255)),
        Math.abs((a and 255) - (b and 255))
    )

    private class Wipe(val strokes: List<Stroke>, val inside: ByteArray, val top: Int, val rows: IntRange?)

    /**
     * پاشبنەمای بڵقەکە دەدۆزێتەوە، پاشان هەرچی لەناویدا گیرۆدە بووە (پیتەکان) بە ڕەنگی دەوروبەری دەیسڕێتەوە.
     * line = true تەنها ئەو دێڕەی پەنجەی لێدراوە.
     */
    private fun wipeText(bmp: Bitmap, tx: Int, ty: Int, line: Boolean): Wipe? {
        val w = bmp.width
        if (tx < 0 || ty < 0 || tx >= w || ty >= bmp.height) return null
        val y0 = maxOf(0, ty - w)
        val h = minOf(bmp.height, ty + w) - y0
        val n = w * h
        val px = IntArray(n)
        bmp.getPixels(px, 0, w, 0, y0, w, h)
        val cy = ty - y0

        // ڕەنگی پاشبنەما = باوترین ڕەنگی دەوروبەری پەنجە
        val count = HashMap<Int, Int>()
        for (y in maxOf(0, cy - 30) until minOf(h, cy + 31) step 2) {
            for (x in maxOf(0, tx - 30) until minOf(w, tx + 31) step 2) {
                val k = px[y * w + x] and 0xF0F0F0
                count[k] = (count[k] ?: 0) + 1
            }
        }
        val bg = (count.maxByOrNull { it.value }?.key ?: return null) or 0x080808
        var seed = -1
        var rad = 0
        while (seed < 0 && rad < 80) {
            for (dy in -rad..rad) {
                for (dx in -rad..rad) {
                    if (seed >= 0 || (Math.abs(dx) != rad && Math.abs(dy) != rad)) continue
                    val x = tx + dx
                    val y = cy + dy
                    if (x in 0 until w && y in 0 until h && diff(px[y * w + x], bg) < 20) seed = y * w + x
                }
            }
            rad++
        }
        if (seed < 0) return null

        val mask = ByteArray(n)
        val stack = IntArray(n)
        var sp = 0
        var area = 0
        var l = seed % w
        var r = l
        var t = seed / w
        var b = t
        mask[seed] = 1
        stack[sp++] = seed
        while (sp > 0) {
            val i = stack[--sp]
            val x = i % w
            val y = i / w
            area++
            if (x < l) l = x
            if (x > r) r = x
            if (y < t) t = y
            if (y > b) b = y
            fun grow(j: Int) {
                if (mask[j].toInt() == 0 && diff(px[j], px[i]) < 14 && diff(px[j], bg) < 130) {
                    mask[j] = 1
                    stack[sp++] = j
                }
            }
            if (x > 0) grow(i - 1)
            if (x < w - 1) grow(i + 1)
            if (y > 0) grow(i - w)
            if (y < h - 1) grow(i + w)
        }
        // پاشبنەمای لاپەڕە خۆیەتی، بڵق نییە
        if (l == 0 && r == w - 1 && area > n * 0.45) return null

        // دەرەوە = ئەوەی لە لێواری چوارچێوەکەوە پێی دەگەیت بێ تێپەڕبوون بە پاشبنەمادا
        val out = ByteArray(n)
        fun push(x: Int, y: Int) {
            val j = y * w + x
            if (mask[j].toInt() == 0 && out[j].toInt() == 0) {
                out[j] = 1
                stack[sp++] = j
            }
        }
        for (x in l..r) {
            push(x, t)
            push(x, b)
        }
        for (y in t..b) {
            push(l, y)
            push(r, y)
        }
        while (sp > 0) {
            val i = stack[--sp]
            val x = i % w
            val y = i / w
            if (x > l) push(x - 1, y)
            if (x < r) push(x + 1, y)
            if (y > t) push(x, y - 1)
            if (y < b) push(x, y + 1)
        }

        // هەر کونێک بچووک بێت پیتە؛ شتی گەورە (وێنە) دەستی لێ نادرێت
        val done = ByteArray(n)
        val letter = ByteArray(n)
        val comp = IntArray(n)
        val rows = BooleanArray(h)
        for (y in t..b) {
            for (x in l..r) {
                val s = y * w + x
                if (mask[s].toInt() != 0 || out[s].toInt() != 0 || done[s].toInt() != 0) continue
                var size = 0
                var k = 0
                comp[size++] = s
                done[s] = 1
                var minX = x
                var maxX = x
                var minY = y
                var maxY = y
                while (k < size) {
                    val c = comp[k++]
                    val cx = c % w
                    val cyy = c / w
                    if (cx < minX) minX = cx
                    if (cx > maxX) maxX = cx
                    if (cyy < minY) minY = cyy
                    if (cyy > maxY) maxY = cyy
                    for (dy in -1..1) {
                        for (dx in -1..1) {
                            val nx = cx + dx
                            val ny = cyy + dy
                            if (nx < l || nx > r || ny < t || ny > b) continue
                            val j = ny * w + nx
                            if (mask[j].toInt() == 0 && out[j].toInt() == 0 && done[j].toInt() == 0) {
                                done[j] = 1
                                comp[size++] = j
                            }
                        }
                    }
                }
                if (maxY - minY <= w * 0.15 && maxX - minX <= w * 0.5) {
                    for (i in 0 until size) {
                        letter[comp[i]] = 1
                        rows[comp[i] / w] = true
                    }
                }
            }
        }

        var from = t
        var to = b
        var band: IntRange? = null
        if (line) {
            var near = -1
            for (y in 0 until h) {
                if (rows[y] && (near < 0 || Math.abs(y - cy) < Math.abs(near - cy))) near = y
            }
            if (near < 0 || Math.abs(near - cy) > w * 0.05) return null
            var a = near
            var z = near
            while ((a - 1 >= 0 && rows[a - 1]) || (a - 2 >= 0 && rows[a - 2])) a--
            while ((z + 1 < h && rows[z + 1]) || (z + 2 < h && rows[z + 2])) z++
            from = a
            to = z
            band = (a + y0)..(z + y0)
        }

        val d = maxOf(2, w / 360)
        val paint = ByteArray(n)
        for (y in from..to) {
            for (x in l..r) {
                if (letter[y * w + x].toInt() == 0) continue
                for (dy in -d..d) {
                    for (dx in -d..d) {
                        val nx = x + dx
                        val ny = y + dy
                        if (nx in 0 until w && ny in 0 until h && out[ny * w + nx].toInt() == 0) paint[ny * w + nx] = 1
                    }
                }
            }
        }

        // هەر پارچەیەک ڕەنگی لای ڕاست و چەپی خۆی وەردەگرێت (بۆ بڵقی ڕەنگی لێڵ)
        val byColor = HashMap<Int, ArrayList<Float>>()
        val fw = w.toFloat()
        for (y in 0 until h) {
            var x = 0
            while (x < w) {
                if (paint[y * w + x].toInt() == 0) {
                    x++
                    continue
                }
                val s = x
                while (x < w && paint[y * w + x].toInt() != 0) x++
                var red = 0
                var green = 0
                var blue = 0
                var m = 0
                for (q in intArrayOf(s - 1, s - 2, x, x + 1)) {
                    if (q < 0 || q >= w) continue
                    val j = y * w + q
                    if (mask[j].toInt() == 0 || paint[j].toInt() != 0) continue
                    red += px[j] shr 16 and 255
                    green += px[j] shr 8 and 255
                    blue += px[j] and 255
                    m++
                }
                val c = if (m > 0) Color.rgb(red / m, green / m, blue / m) else Color.rgb(bg shr 16 and 255, bg shr 8 and 255, bg and 255)
                val list = byColor.getOrPut(c or 0x030303) { ArrayList() }
                list.add(s / fw)
                list.add(x / fw)
                list.add((y + y0) / fw)
            }
        }
        val strokes = byColor.map { Stroke(it.key, -1f / fw, it.value) }

        val inside = ByteArray(n)
        for (y in t..b) {
            for (x in l..r) {
                if (out[y * w + x].toInt() == 0) inside[y * w + x] = 1
            }
        }
        return Wipe(strokes, inside, y0, band)
    }

    private fun column(act: Activity): LinearLayout {
        val col = LinearLayout(act)
        col.orientation = LinearLayout.VERTICAL
        col.layoutDirection = View.LAYOUT_DIRECTION_RTL
        col.setPadding(Ui.dp(act, 16), Ui.dp(act, 16), Ui.dp(act, 16), Ui.dp(act, 16))
        col.background = Ui.round(act, Ui.SURFACE, 22)
        return col
    }

    private fun strip(act: Activity, views: List<View>): HorizontalScrollView {
        val row = LinearLayout(act)
        row.orientation = LinearLayout.HORIZONTAL
        row.gravity = Gravity.CENTER_VERTICAL
        for (v in views) {
            val lp = if (v.layoutParams != null) LinearLayout.LayoutParams(v.layoutParams.width, v.layoutParams.height) else LinearLayout.LayoutParams(WRAP, WRAP)
            lp.marginEnd = Ui.dp(act, 6)
            row.addView(v, lp)
        }
        val sc = HorizontalScrollView(act)
        sc.layoutDirection = View.LAYOUT_DIRECTION_RTL
        sc.isHorizontalScrollBarEnabled = false
        sc.addView(row)
        sc.setPadding(Ui.dp(act, 6), Ui.dp(act, 6), Ui.dp(act, 6), Ui.dp(act, 6))
        return sc
    }

    /** دیالۆگی نووسین: دەق + فۆنت + (بۆ نووسینی نوێ) ڕەنگ و قەبارە */
    private fun textDialog(
        act: Activity, title: String, old: String?, start: String, startFont: String, startColor: Int?, startSize: Int,
        extra: List<Pair<String, () -> Unit>>, onOk: (String, String, Int, Int) -> Unit
    ) {
        val dlg = AlertDialog.Builder(act).create()
        val col = column(act)
        col.addView(Ui.tv(act, title, 17f, Ui.TEXT, true))
        if (old != null) col.addView(Ui.tv(act, "وەرگێڕانی کۆن: " + old, 12f, Ui.MUTED))
        val et = Ui.edit(act, "نووسینەکەت")
        et.setText(start)
        et.minLines = 2
        col.addView(et, LinearLayout.LayoutParams(MATCH, WRAP))

        var fontId = startFont
        val chips = ArrayList<Pair<String, TextView>>()
        fun mark() {
            for (c in chips) c.second.background = Ui.round(act, if (c.first == fontId) Ui.ACCENT else Ui.SURFACE2, 14)
        }
        for (f in fontList(act)) {
            val b = Ui.button(act, f.second, false) { fontId = f.first; mark() }
            b.typeface = font(act, f.first)
            chips.add(f.first to b)
        }
        mark()
        col.addView(strip(act, chips.map { it.second }))

        var color = startColor ?: Color.BLACK
        var size = startSize
        if (startColor != null) {
            val dots = ArrayList<Pair<Int, TextView>>()
            fun markColor() {
                for (d in dots) d.second.text = if (d.first == color) "✓" else " "
            }
            val choices = listOf(Color.BLACK, Color.WHITE, Color.RED, Color.YELLOW, Color.BLUE, Color.GREEN, startColor).distinct()
            for (c in choices) {
                val d = Ui.tv(act, " ", 16f, if (lum(c) > 140) Color.BLACK else Color.WHITE, true)
                d.gravity = Gravity.CENTER
                d.background = Ui.round(act, c, 18)
                d.layoutParams = ViewGroup.LayoutParams(Ui.dp(act, 36), Ui.dp(act, 36))
                d.setOnClickListener { color = c; markColor() }
                dots.add(c to d)
            }
            markColor()
            col.addView(strip(act, dots.map { it.second }))
            col.addView(Ui.tv(act, "قەبارە", 12f, Ui.MUTED))
            val seek = SeekBar(act)
            seek.max = 100
            seek.progress = size
            seek.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(s: SeekBar?, v: Int, user: Boolean) {
                    size = v
                }
                override fun onStartTrackingTouch(s: SeekBar?) {}
                override fun onStopTrackingTouch(s: SeekBar?) {}
            })
            col.addView(seek, LinearLayout.LayoutParams(MATCH, WRAP))
        }

        col.addView(Ui.button(act, "✓ باشە", true) {
            val t = et.text.toString().trim()
            if (t.isNotEmpty()) onOk(t, fontId, color, size)
            dlg.dismiss()
        })
        for (x in extra) col.addView(Ui.button(act, x.first, false) { x.second(); dlg.dismiss() })
        col.addView(Ui.button(act, "پاشگەزبوونەوە", false) { dlg.dismiss() })

        val sv = ScrollView(act)
        sv.addView(col)
        dlg.setView(sv)
        dlg.show()
        dlg.window?.setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
        dlg.window?.setLayout((act.resources.displayMetrics.widthPixels * 0.94).toInt(), WRAP)
    }

    /** لاپەڕەی ناوەڕاستی شاشە دەکاتەوە */
    fun openPaint(act: Activity, centerY: Int, items: List<ChItem>, onDone: () -> Unit) {
        if (!ok()) return
        val r = ratio
        val img = imgs.firstOrNull { centerY >= it.y * r && centerY < (it.y + it.h) * r }
        if (img == null) {
            Toast.makeText(act, "یەکەم «هەموو چاپتەر» بدە و وێنەیەک بهێنە ناوەڕاستی شاشە", Toast.LENGTH_LONG).show()
            return
        }
        restoreAll(act, items)
        val its = ArrayList<ChItem>(items)
        val referer = ref
        val agent = ua
        val cookie = CookieManager.getInstance().getCookie(img.src)
        Toast.makeText(act, "وێنەکە دەکرێتەوە...", Toast.LENGTH_SHORT).show()
        Net.io.execute {
            val bytes = Chapter.fetch(img.src, referer, agent, cookie)
            val bmp = if (bytes == null) null else decode(bytes, 1080)
            Net.ui.post {
                if (bmp == null) {
                    Toast.makeText(act, "وێنەکە نەکرایەوە", Toast.LENGTH_LONG).show()
                } else if (!act.isFinishing) {
                    val start = ((centerY - img.y * r) / (img.h * r)).coerceIn(0f, 1f)
                    showBoard(act, Board(act, bmp, img, its, start), onDone)
                }
            }
        }
    }

    private fun showBoard(act: Activity, board: Board, onDone: () -> Unit) {
        val dlg = Dialog(act, android.R.style.Theme_Black_NoTitleBar)
        val root = LinearLayout(act)
        root.orientation = LinearLayout.VERTICAL
        root.setBackgroundColor(Color.DKGRAY)

        val dot = View(act)
        dot.layoutParams = ViewGroup.LayoutParams(Ui.dp(act, 28), Ui.dp(act, 28))
        fun showColor(c: Int) {
            dot.background = Ui.round(act, c, 14)
        }
        showColor(board.color)

        val tools = ArrayList<Pair<Int, TextView>>()
        fun markTool() {
            for (t in tools) t.second.background = Ui.round(act, if (t.first == board.tool) Ui.ACCENT else Ui.SURFACE2, 14)
        }
        fun tool(id: Int, label: String, hint: String): TextView {
            val b = Ui.button(act, label, false) {
                board.tool = id
                markTool()
                Toast.makeText(act, hint, Toast.LENGTH_SHORT).show()
            }
            tools.add(id to b)
            return b
        }
        board.onPicked = { c -> showColor(c); markTool() }

        board.onNote = { index, nx, ny ->
            val w = board.bmp.width.toFloat()
            val old = if (index >= 0) board.notes[index] else null
            val extra = ArrayList<Pair<String, () -> Unit>>()
            if (old != null) extra.add("🗑 سڕینەوەی ئەم نووسینە" to {
                board.remember()
                board.notes.removeAt(index)
                board.invalidate()
            })
            textDialog(
                act, "🔤 نووسین", null, old?.text ?: "", old?.font ?: "kfont", old?.color ?: Color.BLACK,
                if (old != null) ((old.size - 0.015f) * 1000).toInt().coerceIn(0, 100) else 30, extra
            ) { text, f, c, size ->
                board.remember()
                val n = Note(old?.x ?: nx, old?.y ?: ny, text, f, 0.015f + size / 1000f, c)
                if (old != null) board.notes[index] = n else board.notes.add(n)
                board.invalidate()
            }
        }

        board.onItem = { ci ->
            val now = board.over[ci]
            val extra = ArrayList<Pair<String, () -> Unit>>()
            extra.add("🙈 شاردنەوە (وێنەی ڕەسەن دەربکەوێت)" to {
                board.remember()
                board.over[ci] = Over(true, "", "kfont")
                board.refresh()
            })
            if (now != null) extra.add("↩ گەڕاندنەوەی وەرگێڕانی کۆن" to {
                board.remember()
                board.over.remove(ci)
                board.refresh()
            })
            textDialog(
                act, "✍ وەرگێڕانی خۆم", (ci.tr ?: "").trim(), if (now != null && !now.hide) now.text else "",
                now?.font ?: "kfont", null, 0, extra
            ) { text, f, _, _ ->
                board.remember()
                board.over[ci] = Over(false, text, f)
                board.refresh()
            }
        }

        fun bar(): LinearLayout {
            val b = LinearLayout(act)
            b.orientation = LinearLayout.HORIZONTAL
            b.layoutDirection = View.LAYOUT_DIRECTION_RTL
            b.setBackgroundColor(Ui.SURFACE)
            b.setPadding(Ui.dp(act, 6), Ui.dp(act, 6), Ui.dp(act, 6), Ui.dp(act, 6))
            return b
        }
        fun add(b: LinearLayout, label: String, click: () -> Unit) {
            val lp = LinearLayout.LayoutParams(0, WRAP, 1f)
            lp.marginEnd = Ui.dp(act, 4)
            b.addView(Ui.button(act, label, false) { click() }, lp)
        }

        val top = bar()
        add(top, "✓ پاشەکەوت") {
            board.save()
            dlg.dismiss()
            Toast.makeText(act, "✓ پاشەکەوت کرا. بۆ یەک فایل «📄 PDF» دابگرە", Toast.LENGTH_LONG).show()
        }
        add(top, "↶ گەڕانەوە") { board.undo() }
        add(top, "✕ داخستن") { dlg.dismiss() }
        root.addView(board, LinearLayout.LayoutParams(MATCH, 0, 1f))

        val row1 = strip(
            act, listOf(
                tool(BUBBLE, "🫧 سڕینەوەی بڵق", "دەست لە ناو بڵقەکە بدە"),
                tool(LINE, "➖ سڕینەوەی دێڕ", "دەست لە دێڕەکە بدە"),
                tool(BRUSH, "🖌 سپیکردنەوە", "بە پەنجە بۆیاغ بکە"),
                tool(ERASE, "🧽 لابردنی سپیکردنەوە", "بەسەر سپیکردنەوەکەدا بیهێنە"),
                tool(TEXT, "🔤 نووسین", "دەست لە وەرگێڕانێک یان شوێنێکی بەتاڵ بدە"),
                Ui.button(act, "🗑 هەموو سپیکردنەوەکان", false) {
                    board.remember()
                    board.strokes.clear()
                    board.invalidate()
                }
            )
        )
        row1.setBackgroundColor(Ui.SURFACE)
        root.addView(row1, LinearLayout.LayoutParams(MATCH, WRAP))
        markTool()

        fun pickColor(c: Int) {
            board.tool = BRUSH
            board.color = c
            showColor(c)
            markTool()
        }
        val row2 = strip(
            act, listOf(
                dot,
                Ui.button(act, "⬜ سپی", false) { pickColor(Color.WHITE) },
                Ui.button(act, "⬛ ڕەش", false) { pickColor(Color.BLACK) },
                Ui.button(act, "💧 ڕەنگ لە وێنە", false) {
                    board.tool = PICK
                    markTool()
                    Toast.makeText(act, "دەست لە ڕەنگێکی وێنەکە بدە", Toast.LENGTH_SHORT).show()
                }
            )
        )
        row2.setBackgroundColor(Ui.SURFACE)
        root.addView(row2, LinearLayout.LayoutParams(MATCH, WRAP))

        val seek = SeekBar(act)
        seek.max = 150
        seek.progress = board.sizePx.toInt()
        seek.setBackgroundColor(Ui.SURFACE)
        seek.setPadding(Ui.dp(act, 24), Ui.dp(act, 14), Ui.dp(act, 24), Ui.dp(act, 14))
        seek.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(s: SeekBar?, v: Int, user: Boolean) {
                board.sizePx = maxOf(4, v).toFloat()
            }
            override fun onStartTrackingTouch(s: SeekBar?) {}
            override fun onStopTrackingTouch(s: SeekBar?) {}
        })
        root.addView(seek, LinearLayout.LayoutParams(MATCH, WRAP))

        root.addView(top, LinearLayout.LayoutParams(MATCH, WRAP))

        // Android 15: ناوەڕۆک نەچێتە ژێر شریتی سەرەوە و خوارەوەی مۆبایل
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val b = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(b.left, b.top, b.right, b.bottom)
            WindowInsetsCompat.CONSUMED
        }

        // پاش داخستن چینەکانی سەر لاپەڕەکە نوێ دەکرێنەوە
        dlg.setOnDismissListener {
            val box = paintBox
            if (box != null) {
                for (i in box.childCount - 1 downTo 0) {
                    val v = box.getChildAt(i)
                    if (v is PaintLayer || v is TopLayer) box.removeViewAt(i)
                    else v.visibility = View.VISIBLE
                }
            }
            onDone()
        }
        dlg.setContentView(root)
        dlg.show()
    }

    // ------------------------------------------------------------------ PDF (یەک فایل، کوالێتی 4K)

    private const val OUT_W = 2160     // پانی لاپەڕە (4K بە ستوونی)
    private const val SLICE = 3200     // بەرزی هەر لاپەڕەیەک، تا میمۆری پڕ نەبێت

    private class Prog(val dlg: AlertDialog, val tv: TextView)

    private fun prog(act: Activity, text: String): Prog {
        val dlg = AlertDialog.Builder(act).create()
        dlg.setCancelable(false)
        val col = column(act)
        col.addView(Ui.tv(act, "📄 دروستکردنی PDF", 17f, Ui.TEXT, true))
        val tv = Ui.tv(act, text, 13f, Ui.ACCENT2)
        tv.setPadding(0, Ui.dp(act, 10), 0, 0)
        col.addView(tv)
        dlg.setView(col)
        dlg.show()
        dlg.window?.setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
        dlg.window?.setLayout((act.resources.displayMetrics.widthPixels * 0.9).toInt(), WRAP)
        return Prog(dlg, tv)
    }

    private fun safeName(t: String): String {
        val s = t.replace(Regex("[\\\\/:*?\"<>|\\n]"), " ").trim().take(60)
        return if (s.isBlank()) "chapter" else s
    }

    /** PDF ـێک کە لاپەڕە بە لاپەڕە ڕاستەوخۆ دەنووسرێت، بۆیە چاپتەرەکە هەرچەند درێژ بێت یەک فایلە */
    private class PdfFile(file: File) {
        private val out = BufferedOutputStream(FileOutputStream(file))
        private var pos = 0L
        private val offsets = HashMap<Int, Long>()
        private val pages = ArrayList<Int>()
        private var next = 3 // 1 = catalog, 2 = pages

        private fun raw(b: ByteArray) {
            out.write(b)
            pos += b.size
        }

        private fun text(s: String) = raw(s.toByteArray(Charsets.US_ASCII))

        private fun obj(id: Int, body: String) {
            offsets[id] = pos
            text("$id 0 obj\n$body\nendobj\n")
        }

        private fun stream(id: Int, dict: String, data: ByteArray) {
            offsets[id] = pos
            text("$id 0 obj\n<< $dict /Length ${data.size} >>\nstream\n")
            raw(data)
            text("\nendstream\nendobj\n")
        }

        fun start() = text("%PDF-1.4\n")

        fun page(bmp: Bitmap) {
            val jpg = ByteArrayOutputStream()
            bmp.compress(Bitmap.CompressFormat.JPEG, 93, jpg)
            val img = next++
            val content = next++
            val page = next++
            val w = bmp.width
            val h = bmp.height
            stream(img, "/Type /XObject /Subtype /Image /Width $w /Height $h /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode", jpg.toByteArray())
            stream(content, "", "q $w 0 0 $h 0 0 cm /I Do Q".toByteArray(Charsets.US_ASCII))
            obj(page, "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 $w $h] /Resources << /XObject << /I $img 0 R >> >> /Contents $content 0 R >>")
            pages.add(page)
        }

        val count: Int get() = pages.size

        fun finish() {
            obj(1, "<< /Type /Catalog /Pages 2 0 R >>")
            obj(2, "<< /Type /Pages /Count ${pages.size} /Kids [${pages.joinToString(" ") { "$it 0 R" }}] >>")
            val xref = pos
            text("xref\n0 $next\n0000000000 65535 f \n")
            for (i in 1 until next) text(String.format(Locale.US, "%010d 00000 n \n", offsets[i] ?: 0L))
            text("trailer\n<< /Size $next /Root 1 0 R >>\nstartxref\n$xref\n%%EOF\n")
            out.close()
        }

        fun abort() {
            try { out.close() } catch (e: Throwable) { }
        }
    }

    /** فایلە تەواوبووەکە دەباتە Downloads ، شوێنەکەی دەگەڕێنێتەوە */
    private fun publish(act: Activity, tmp: File, fileName: String): String? {
        return try {
            if (Build.VERSION.SDK_INT >= 29) {
                val cv = ContentValues()
                cv.put(MediaStore.Downloads.DISPLAY_NAME, fileName)
                cv.put(MediaStore.Downloads.MIME_TYPE, "application/pdf")
                cv.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/KurdishManhwa")
                val uri = act.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv) ?: return null
                try {
                    val os = act.contentResolver.openOutputStream(uri) ?: throw java.io.IOException("no stream")
                    os.use { o -> tmp.inputStream().use { it.copyTo(o) } }
                } catch (e: Throwable) {
                    act.contentResolver.delete(uri, null, null)
                    throw e
                }
                "Downloads/KurdishManhwa"
            } else {
                val d = File(act.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "KurdishManhwa")
                d.mkdirs()
                tmp.copyTo(File(d, fileName), true)
                d.absolutePath
            }
        } catch (e: Throwable) {
            null
        }
    }

    /** وێنەی لاپەڕە بۆ ستۆدیۆ */
    private fun decode(bytes: ByteArray, maxW: Int): Bitmap? {
        return try {
            val bo = BitmapFactory.Options()
            bo.inJustDecodeBounds = true
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bo)
            if (bo.outWidth <= 0 || bo.outHeight <= 0) return null
            var n = 1
            while (bo.outWidth / (n * 2) >= maxW) n *= 2
            val o = BitmapFactory.Options()
            o.inSampleSize = n
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, o)
        } catch (e: Throwable) {
            null
        }
    }

    /** هەموو چاپتەری وەرگێڕدراو دەکات بە یەک PDF */
    fun exportTranslated(act: Activity, title: String, items: List<ChItem>) {
        if (!ok()) return
        val list = ArrayList<Chapter.Img>(imgs)
        if (list.isEmpty()) {
            Toast.makeText(act, "یەکەم دوگمەی «هەموو چاپتەر» بدە تا وەربگێڕدرێت", Toast.LENGTH_LONG).show()
            return
        }
        list.sortBy { it.y }
        val its = ArrayList<ChItem>(items)
        for (ci in its) restore(act, ci)
        val overs = HashMap<ChItem, Over>()
        for (ci in its) findOver(act, ci)?.let { overs[ci] = it }
        // خوێندنەوەی پاشەکەوتکراوەکان و فۆنتەکان لە پێشەوە، تا Thread ی PDF دەستی لە cache نەکەوێت
        val saved = list.map { loadPage(act, it.src) }
        fontList(act)
        val r = ratio
        val rf = ref
        val uag = ua
        val cm = CookieManager.getInstance()
        val cookies = list.map { cm.getCookie(it.src) }
        val p = prog(act, "...")
        Net.io.execute {
            val tmp = File(act.cacheDir, "export.pdf")
            var pdf: PdfFile? = null
            var missing = 0
            var where: String? = null
            try {
                val doc = PdfFile(tmp)
                pdf = doc
                doc.start()
                val paint = Paint(Paint.FILTER_BITMAP_FLAG or Paint.DITHER_FLAG)
                for ((i, img) in list.withIndex()) {
                    Net.ui.post { p.tv.text = "وێنە " + (i + 1) + " / " + list.size }
                    // ئەگەر دانەبەزی جارێکی تر هەوڵ دەدات
                    val bytes = Chapter.fetch(img.src, rf, uag, cookies[i])
                        ?: Chapter.fetch(img.src, rf, uag, cookies[i])
                    val src = if (bytes == null) null else BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                    if (src == null) {
                        missing++
                        continue
                    }
                    val total = (src.height.toLong() * OUT_W / src.width).toInt().coerceAtLeast(1)
                    var y = 0
                    while (y < total) {
                        val h = minOf(SLICE, total - y)
                        val out = Bitmap.createBitmap(OUT_W, h, Bitmap.Config.ARGB_8888)
                        val c = Canvas(out)
                        c.drawColor(Color.WHITE)
                        c.translate(0f, -y.toFloat())
                        c.drawBitmap(src, null, Rect(0, 0, OUT_W, total), paint)
                        drawStrokes(c, saved[i].strokes, OUT_W.toFloat())
                        drawItems(act, c, OUT_W, img, r, its, overs, true)
                        drawNotes(act, c, saved[i].notes, OUT_W.toFloat())
                        doc.page(out)
                        out.recycle()
                        y += h
                    }
                    src.recycle()
                }
                if (doc.count > 0) {
                    doc.finish()
                    where = publish(act, tmp, safeName(title) + ".pdf")
                } else {
                    doc.abort()
                }
            } catch (e: Throwable) {
                pdf?.abort()
                where = null
            }
            tmp.delete()
            val done = where
            val msg = if (done == null) {
                "✗ PDF دروست نەکرا (ئینتەرنێت و بۆشایی مۆبایلەکە بپشکنە)"
            } else {
                (if (missing > 0) "⚠ " + missing + " وێنە نەهاتن، PDF ناتەواوە" else "✓ PDF پاشەکەوت کرا") + ":\n" + done
            }
            Net.ui.post {
                try { p.dlg.dismiss() } catch (e: Throwable) { }
                Toast.makeText(act, msg, Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun drawItems(act: Activity, c: Canvas, bw: Int, img: Chapter.Img, r: Float, items: List<ChItem>, over: Map<ChItem, Over>, normal: Boolean) {
        val wPx = img.w * r
        if (wPx <= 0f) return
        val s = bw / wPx
        val l0 = img.x * r
        val t0 = img.y * r
        val paint = Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG)
        val tf = Fonts.get(act)
        for (ci in items) {
            val ov = over[ci]
            if (ov != null && ov.hide) continue
            if (ov == null && !normal) continue
            val tr = ov?.text ?: ci.tr ?: continue
            if (tr.isEmpty()) continue
            val cx = ci.px + ci.w / 2f
            val cy = ci.py + ci.h / 2f
            if (cx < l0 || cx > l0 + wPx || cy < t0 || cy > t0 + img.h * r) continue
            val l = (ci.px - l0) * s
            val t = (ci.py - t0) * s
            val w = ci.w * s
            val h = ci.h * s
            val fill = ci.fill
            if (fill != null) {
                val ins = ci.inset ?: intArrayOf(0, 0, 0, 0)
                val dst = RectF(l + ins[0] * s, t + ins[1] * s, l + w - ins[2] * s, t + h - ins[3] * s)
                c.drawBitmap(fill, null, dst, paint)
            } else {
                paint.color = ci.bg
                c.drawRoundRect(RectF(l, t, l + w, t + h), 14f * s, 14f * s, paint)
            }
            val text = tr.trim()
            if (text.isEmpty()) continue
            val k = if (ok()) findScale(act, ci) else 1f
            val gx = w * (k - 1f) / 2f
            val gy = h * (k - 1f) / 2f
            drawText(c, text, if (ov != null) font(act, ov.font) else tf, l - gx, t - gy, w * k, h * k, ci, s * k)
        }
    }

    private fun drawText(c: Canvas, text: String, tf: Typeface, l: Float, t: Float, w: Float, h: Float, ci: ChItem, s: Float) {
        val pad = 6f * s
        val aw = (w - 2 * pad).toInt().coerceAtLeast(10)
        val ah = (h - 2 * pad).coerceAtLeast(10f)
        val tp = TextPaint(Paint.ANTI_ALIAS_FLAG)
        tp.typeface = tf
        if (Fonts.custom) {
            try { tp.setFontVariationSettings("'wght' 850") } catch (e: Throwable) { }
        }
        val col = ci.textColor ?: (if (lum(ci.bg) > 150) Color.BLACK else Color.WHITE)
        tp.color = col
        val glow = ci.glow
        val shadow = glow ?: (if (lum(col) > 140) Color.BLACK else Color.WHITE)
        tp.setShadowLayer(if (glow != null) 12f * s else 4f * s, 0f, 0f, shadow)

        var size = minOf(ah * 0.5f, 90f * s)
        var layout: StaticLayout? = null
        while (size >= 8f * s) {
            tp.textSize = size
            val lay = StaticLayout.Builder.obtain(text, 0, text.length, tp, aw)
                .setAlignment(Layout.Alignment.ALIGN_CENTER)
                .setLineSpacing(0f, 1.05f)
                .setIncludePad(false)
                .build()
            layout = lay
            if (lay.height <= ah) break
            size -= maxOf(1f, size * 0.06f)
        }
        val lay = layout ?: return
        c.save()
        c.translate(l + pad, t + pad + maxOf(0f, (ah - lay.height) / 2f))
        lay.draw(c)
        c.restore()
    }
}
'''


def log(m):
    print("[patch2] " + m)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def insert_before(path, prefix, new_lines, marker):
    if not os.path.exists(path):
        log("WARNING file missing: " + path)
        return False
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    if any(marker in l for l in lines):
        log("already patched: " + path + " [" + marker + "]")
        return True
    for i, l in enumerate(lines):
        if l.strip().startswith(prefix):
            indent = l[: len(l) - len(l.lstrip())]
            lines[i:i] = [indent + x for x in new_lines]
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            log("patched: " + path + " [" + marker + "]")
            return True
    log("WARNING anchor not found in " + path + " -> " + prefix)
    return False


def main():
    web = BASE + "/Web.kt"
    chap = BASE + "/Chapter.kt"
    speed = BASE + "/Speed.kt"
    if not os.path.exists(web) or not os.path.exists(chap):
        log("WARNING admin features SKIPPED (Web.kt / Chapter.kt missing)")
        return

    # ---- ئەدمین: یان هەمووی زیاد دەبێت یان هیچی (بۆ ئەوەی بیڵد نەشکێت)
    saved = {p: read(p) for p in (web, chap, speed) if os.path.exists(p)}
    results = []

    def need(*args):
        results.append(insert_before(*args))

    need(chap, "var gem = false", ["var locked = false"], "var locked")

    need(chap, "raw.add(Merge.Item(", ["if (Sfx.isArt(b)) continue"], "Sfx.isArt(")

    # ---- ئەدمین: Web.kt
    need(
        web, "var onFullscreen:",
        [
            "private val adminBtns = ArrayList<View>()",
            "fun adminShow() {",
            "    val on = Admin.ok()",
            "    for (b in adminBtns) b.visibility = if (on) View.VISIBLE else View.GONE",
            "}",
            "fun adminRefresh() {",
            "    for (ci in chItems) {",
            "        val tv = ci.view ?: continue",
            "        Admin.hook(act, tv, ci) { chSync() }",
            "    }",
            "}",
        ],
        "private val adminBtns",
    )
    need(
        web, "val fsBtn = Ui.button(act,",
        [
            "val edBtn = Ui.button(act, \"✏️ دەستکاری: کوژاوەتەوە\", false)",
            "edBtn.setOnClickListener {",
            "    Admin.editOn = !Admin.editOn",
            "    edBtn.text = if (Admin.editOn) \"✏️ دەستکاری: چالاکە\" else \"✏️ دەستکاری: کوژاوەتەوە\"",
            "    adminRefresh()",
            "}",
            "val edLp = LinearLayout.LayoutParams(WW, WW)",
            "edLp.marginEnd = dp(8)",
            "row.addView(edBtn, edLp)",
            "val pdfBtn = Ui.button(act, \"📄 PDF\", false) { Admin.exportTranslated(act, web.title ?: \"chapter\", chItems) }",
            "val pdfLp = LinearLayout.LayoutParams(WW, WW)",
            "pdfLp.marginEnd = dp(8)",
            "row.addView(pdfBtn, pdfLp)",
            "val wBtn = Ui.button(act, \"🖌 ستۆدیۆ\", false) { Admin.openPaint(act, web.scrollY + web.height / 2, chItems) { chSync() } }",
            "val wLp = LinearLayout.LayoutParams(WW, WW)",
            "wLp.marginEnd = dp(8)",
            "row.addView(wBtn, wLp)",
            "wBtn.visibility = View.GONE",
            "adminBtns.add(wBtn)",
            "edBtn.visibility = View.GONE",
            "pdfBtn.visibility = View.GONE",
            "adminBtns.add(edBtn)",
            "adminBtns.add(pdfBtn)",
        ],
        "adminBtns.add(edBtn)",
    )
    need(web, "val snap = ArrayList<Dl.Snap>()", ["Admin.restoreAll(act, chItems)"], "Admin.restoreAll(")
    need(web, "if (chItems.isEmpty()) return", ["Admin.syncPaint(act, chOverlay, web.scrollX, web.scrollY, chItems)"], "Admin.syncPaint(")
    need(web, "ci.view = v", ["Admin.hook(act, v, ci) { chSync() } // admin-sync"], "// admin-sync")
    need(web, "if (!loaded) {", ["adminShow() // admin-onshown"], "// admin-onshown")
    need(
        web, "chImgTotal = arr.length()",
        ["Admin.imgs.clear(); Admin.ratio = ratio; Admin.ref = ref; Admin.ua = ua"],
        "Admin.imgs.clear()",
    )
    need(web, "Chapter.workers.execute {", ["Admin.imgs.add(img)"], "Admin.imgs.add(")
    need(web, "if (!gem && ci.gem) return", ["if (ci.locked) return"], "ci.locked")

    # ---- لەسەر وێنە تەنها پیتەکان بسڕەرەوە، نەک چوارگۆشە
    need(speed, "if (w * h > 700000) return null", ["ArtFill.dark(bmp, box)?.let { return it }"], "ArtFill.dark(bmp, box)")
    need(speed, "if (w * h > 700000) return null", ["if (w * h > 700000) return ArtFill.build(bmp, box) // big"], "ArtFill.build(bmp, box) // big")
    need(speed, "val thr = if (uniform)", ["if (!uniform) return ArtFill.build(bmp, box)"], "!uniform) return ArtFill")
    need(speed, "if (ink > 30 && gone < ink * 0.6)", ["if (ink > 30 && gone < ink * 0.6) return ArtFill.build(bmp, box) // art"], "ArtFill.build(bmp, box) // art")

    # ---- چوونەژوورەوەی بێدەنگ ئەگەر وەڵامی نەبوو، دوای ١٠ چرکە دوگمەکە دەردەکەوێت
    insert_before(
        BASE + "/Auth.kt", "Auth.signIn(act, true) { err ->",
        [
            "col.postDelayed({",
            "    if (gate === col && btn.visibility != View.VISIBLE) {",
            "        btn.visibility = View.VISIBLE",
            "        status.text = \"ئینتەرنێت خاوە یان وەڵام نەهات. دووبارە هەوڵبدەرەوە.\"",
            "    }",
            "}, 10000L) // login-timeout",
        ],
        "// login-timeout",
    )

    # ---- هۆکاری ڕاستەقینەی سەرنەکەوتنی /chapter پیشان بدە
    insert_before(
        BASE + "/Auth.kt", "m.contains(\"HTTP 429\") -> {",
        [
            "m.contains(\"HTTP 402\") -> { // quota-reason",
            "    Toast.makeText(act, \"ماوەی ئەکاونتەکەت تەواو بووە یان ڕاگیراوە. پەیوەندی بە ئەدمین بکە.\", Toast.LENGTH_LONG).show()",
            "    cb(false)",
            "}",
            "m.contains(\"LOGIN_REQUIRED\") -> {",
            "    Toast.makeText(act, \"چوونەژوورەوەکەت بەسەرچووە. ئەپەکە دابخە و بیکەرەوە.\", Toast.LENGTH_LONG).show()",
            "    cb(false)",
            "}",
            "!m.contains(\"HTTP 429\") -> {",
            "    Toast.makeText(act, \"سێرڤەر سەرنەکەوت: \" + m.take(90), Toast.LENGTH_LONG).show()",
            "    cb(false)",
            "}",
        ],
        "// quota-reason",
    )

    if not all(results):
        for p, text in saved.items():
            write(p, text)
        log("WARNING admin features SKIPPED (an anchor is missing, see above)")
        return
    write(BASE + "/Admin.kt", ADMIN_KT)
    log("wrote Admin.kt")


main()
