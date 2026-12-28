#!/usr/bin/env python3
# patch2.py : Admin.kt (دەستکاری دەق + PDF بۆ ئەدمین)
# لە workflow دا دوای `python3 patch.py` بانگ دەکرێت. ئەگەر شوێنێک نەدۆزرایەوە هیچ شتێک ناگۆڕێت و تەنها ئاگادار دەکاتەوە.
import os

BASE = "app/src/main/java/com/kurdish/manhwareal"

ADMIN_KT = r'''package com.kurdish.manhwareal

import android.app.Activity
import android.app.Dialog
import android.content.Context
import android.graphics.Matrix
import android.graphics.Path
import android.graphics.Picture
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.widget.FrameLayout
import android.widget.SeekBar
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
import android.graphics.pdf.PdfDocument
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
import java.io.File
import java.io.FileOutputStream

/**
 * تایبەتمەندییەکانی ئەدمین:
 *  - دەستکاری / سڕینەوەی دەقی وەرگێڕدراو لەسەر چاپتەر (دوای «هەموو چاپتەر»)
 *  - دروستکردنی PDF لە چاپتەری وەرگێڕدراو
 */
object Admin {
    @Volatile var editOn = false
    val imgs = ArrayList<Chapter.Img>()
    @Volatile var ratio = 1f
    @Volatile var ref = ""
    @Volatile var ua = ""

    private const val MAXH = 4000
    private const val PART_PIXELS = 40_000_000L // زۆرترین پیکسڵ لە یەک PDF دا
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

        val save = Ui.button(act, "پاشەکەوت", true) {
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

    // ------------------------------------------------------------------ فڵچەی سپیکردنەوە

    /** هەموو ژمارەکان بەپێی پانی وێنەکەن، بۆیە لە هەر قەبارەیەکدا وەک خۆیان دەمێنن */
    private class Stroke(val color: Int, val size: Float, val pts: ArrayList<Float>)

    private fun srcKey(src: String): String {
        val path = src.substringBefore('?')
        return if (Regex("(?i)\\.(jpe?g|png|webp|gif|avif)$").containsMatchIn(path)) path else src
    }

    private fun paintPrefs(act: Activity) = act.getSharedPreferences("admin_paint", Activity.MODE_PRIVATE)

    private fun loadStrokes(act: Activity, src: String): ArrayList<Stroke> {
        val out = ArrayList<Stroke>()
        try {
            val arr = JSONArray(paintPrefs(act).getString(srcKey(src), "[]"))
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                val a = o.getJSONArray("p")
                val pts = ArrayList<Float>()
                for (k in 0 until a.length()) pts.add(a.getDouble(k).toFloat())
                out.add(Stroke(o.getInt("c"), o.getDouble("s").toFloat(), pts))
            }
        } catch (e: Exception) {
        }
        return out
    }

    private fun saveStrokes(act: Activity, src: String, list: List<Stroke>) {
        val arr = JSONArray()
        for (st in list) {
            val a = JSONArray()
            for (v in st.pts) a.put(v.toDouble())
            arr.put(JSONObject().put("c", st.color).put("s", st.size.toDouble()).put("p", a))
        }
        paintPrefs(act).edit().putString(srcKey(src), arr.toString()).apply()
    }

    private fun drawStrokes(c: Canvas, list: List<Stroke>, width: Float) {
        val p = Paint(Paint.ANTI_ALIAS_FLAG)
        p.strokeCap = Paint.Cap.ROUND
        p.strokeJoin = Paint.Join.ROUND
        for (st in list) {
            if (st.pts.size < 2) continue
            p.color = st.color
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
    }

    /** چینی سپیکردنەوە لەسەر لاپەڕەی وێب (لەژێر نووسینە کوردییەکان) */
    private class PaintLayer(ctx: Context, val key: String) : View(ctx) {
        var list: List<Stroke> = emptyList()
        override fun onDraw(canvas: Canvas) {
            drawStrokes(canvas, list, width.toFloat())
        }
    }

    private var paintBox: ViewGroup? = null

    fun syncPaint(act: Activity, box: ViewGroup, sx: Int, sy: Int) {
        paintBox = box
        val have = HashMap<String, PaintLayer>()
        for (i in box.childCount - 1 downTo 0) {
            val v = box.getChildAt(i)
            if (v is PaintLayer) have[v.key] = v
        }
        if (!ok()) {
            for (v in have.values) box.removeView(v)
            return
        }
        val r = ratio
        for (im in imgs) {
            val key = srcKey(im.src)
            var v = have[key]
            if (v == null) {
                val list = loadStrokes(act, im.src)
                if (list.isEmpty()) continue
                v = PaintLayer(act, key)
                v.list = list
                box.addView(v, 0, FrameLayout.LayoutParams((im.w * r).toInt(), (im.h * r).toInt(), Gravity.TOP or Gravity.LEFT))
                have[key] = v
            }
            v.translationX = im.x * r - sx
            v.translationY = im.y * r - sy
        }
    }

    /** یەک پەنجە = فڵچە ، دوو پەنجە = گەورەکردن و جووڵاندن */
    private class Board(
        ctx: Context, val bmp: Bitmap, val text: Picture, val list: ArrayList<Stroke>, private val startY: Float
    ) : View(ctx) {
        var color = Color.WHITE
        var sizePx = 40f
        var picking = false
        var onPicked: (Int) -> Unit = {}
        private val m = Matrix()
        private val inv = Matrix()
        private var cur: Stroke? = null
        private var multi = false
        private var lastX = 0f
        private var lastY = 0f
        private val bp = Paint(Paint.FILTER_BITMAP_FLAG)
        private val zoom = ScaleGestureDetector(ctx, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
            override fun onScale(d: ScaleGestureDetector): Boolean {
                m.postScale(d.scaleFactor, d.scaleFactor, d.focusX, d.focusY)
                invalidate()
                return true
            }
        })

        override fun onSizeChanged(w: Int, h: Int, ow: Int, oh: Int) {
            val s = w.toFloat() / bmp.width
            m.setScale(s, s)
            val top = (h / 2f - startY * bmp.height * s).coerceIn(minOf(0f, h - bmp.height * s), 0f)
            m.postTranslate(0f, top)
        }

        override fun onDraw(canvas: Canvas) {
            canvas.save()
            canvas.concat(m)
            canvas.drawBitmap(bmp, 0f, 0f, bp)
            drawStrokes(canvas, list, bmp.width.toFloat())
            canvas.drawPicture(text)
            canvas.restore()
        }

        private fun toImage(x: Float, y: Float): FloatArray {
            m.invert(inv)
            val a = floatArrayOf(x, y)
            inv.mapPoints(a)
            return a
        }

        private fun focus(e: MotionEvent, skip: Int): FloatArray {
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
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    multi = false
                    val a = toImage(e.x, e.y)
                    if (picking) {
                        val x = a[0].toInt()
                        val y = a[1].toInt()
                        if (x >= 0 && y >= 0 && x < bmp.width && y < bmp.height) {
                            color = bmp.getPixel(x, y)
                            picking = false
                            multi = true
                            onPicked(color)
                        }
                    } else {
                        // قەبارەی فڵچە لەسەر شاشە جێگیرە، کە گەورەی بکەیت ورد دەبێتەوە
                        val values = FloatArray(9)
                        m.getValues(values)
                        val w = bmp.width.toFloat()
                        val st = Stroke(color, sizePx / values[Matrix.MSCALE_X] / w, arrayListOf(a[0] / w, a[1] / w))
                        list.add(st)
                        cur = st
                    }
                }
                MotionEvent.ACTION_POINTER_DOWN -> {
                    cur?.let { list.remove(it) }
                    cur = null
                    multi = true
                    val f = focus(e, -1)
                    lastX = f[0]
                    lastY = f[1]
                }
                MotionEvent.ACTION_POINTER_UP -> {
                    val f = focus(e, e.actionIndex)
                    lastX = f[0]
                    lastY = f[1]
                }
                MotionEvent.ACTION_MOVE -> {
                    if (multi) {
                        if (e.pointerCount > 1) {
                            val f = focus(e, -1)
                            m.postTranslate(f[0] - lastX, f[1] - lastY)
                            lastX = f[0]
                            lastY = f[1]
                        }
                    } else {
                        val st = cur
                        if (st != null) {
                            val a = toImage(e.x, e.y)
                            st.pts.add(a[0] / bmp.width)
                            st.pts.add(a[1] / bmp.width)
                        }
                    }
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> cur = null
            }
            invalidate()
            return true
        }
    }

    /** لاپەڕەی ناوەڕاستی شاشە دەکاتەوە بۆ سپیکردنەوە */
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
                    showBoard(act, img, bmp, its, start, onDone)
                }
            }
        }
    }

    private fun showBoard(act: Activity, img: Chapter.Img, bmp: Bitmap, items: List<ChItem>, start: Float, onDone: () -> Unit) {
        val text = Picture()
        drawItems(act, text.beginRecording(bmp.width, bmp.height), bmp.width, img, ratio, items)
        text.endRecording()

        val dlg = Dialog(act, android.R.style.Theme_Black_NoTitleBar)
        val root = LinearLayout(act)
        root.orientation = LinearLayout.VERTICAL
        root.setBackgroundColor(Color.DKGRAY)
        val board = Board(act, bmp, text, loadStrokes(act, img.src), start)

        val dot = View(act)
        fun showColor(c: Int) {
            dot.background = Ui.round(act, c, 14)
        }
        showColor(board.color)
        board.onPicked = { c -> showColor(c) }

        fun bar(): LinearLayout {
            val b = LinearLayout(act)
            b.orientation = LinearLayout.HORIZONTAL
            b.gravity = Gravity.CENTER_VERTICAL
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
            saveStrokes(act, img.src, board.list)
            dlg.dismiss()
        }
        add(top, "↶ گەڕانەوە") {
            if (board.list.isNotEmpty()) board.list.removeAt(board.list.size - 1)
            board.invalidate()
        }
        add(top, "✕ داخستن") { dlg.dismiss() }
        root.addView(top, LinearLayout.LayoutParams(MATCH, WRAP))
        root.addView(board, LinearLayout.LayoutParams(MATCH, 0, 1f))

        val colors = bar()
        colors.addView(dot, LinearLayout.LayoutParams(Ui.dp(act, 28), Ui.dp(act, 28)))
        add(colors, "⬜ سپی") {
            board.picking = false
            board.color = Color.WHITE
            showColor(Color.WHITE)
        }
        add(colors, "⬛ ڕەش") {
            board.picking = false
            board.color = Color.BLACK
            showColor(Color.BLACK)
        }
        add(colors, "💧 ڕەنگ لە وێنە") {
            board.picking = true
            Toast.makeText(act, "دەست لە ڕەنگێکی وێنەکە بدە", Toast.LENGTH_SHORT).show()
        }
        root.addView(colors, LinearLayout.LayoutParams(MATCH, WRAP))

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

        // پاش داخستن چینی سپیکردنەوە لەسەر لاپەڕەکە نوێ دەکرێتەوە
        dlg.setOnDismissListener {
            val box = paintBox
            if (box != null) {
                for (i in box.childCount - 1 downTo 0) if (box.getChildAt(i) is PaintLayer) box.removeViewAt(i)
            }
            onDone()
        }
        dlg.setContentView(root)
        dlg.show()
    }

    // ------------------------------------------------------------------ PDF

    private class Prog(val dlg: AlertDialog, val tv: TextView)

    private fun prog(act: Activity, text: String): Prog {
        val dlg = AlertDialog.Builder(act).create()
        dlg.setCancelable(false)
        val col = LinearLayout(act)
        col.orientation = LinearLayout.VERTICAL
        col.layoutDirection = View.LAYOUT_DIRECTION_RTL
        col.setPadding(Ui.dp(act, 18), Ui.dp(act, 18), Ui.dp(act, 18), Ui.dp(act, 18))
        col.background = Ui.round(act, Ui.SURFACE, 22)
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

    private fun decode(bytes: ByteArray, maxW: Int): Bitmap? {
        return try {
            val bo = BitmapFactory.Options()
            bo.inJustDecodeBounds = true
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bo)
            if (bo.outWidth <= 0 || bo.outHeight <= 0) return null
            var s = 1
            while (bo.outWidth / (s * 2) >= maxW) s *= 2
            val o = BitmapFactory.Options()
            o.inSampleSize = s
            val src = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, o) ?: return null
            val w = minOf(src.width, maxW)
            val h = (src.height.toLong() * w / src.width).toInt().coerceAtLeast(1)
            val out = Bitmap.createBitmap(w, h, Bitmap.Config.RGB_565)
            val c = Canvas(out)
            c.drawColor(Color.WHITE)
            c.drawBitmap(src, null, Rect(0, 0, w, h), Paint(Paint.FILTER_BITMAP_FLAG))
            src.recycle()
            out
        } catch (e: Throwable) {
            null
        }
    }

    private fun addPages(pdf: PdfDocument, bmp: Bitmap, counter: IntArray) {
        var y = 0
        while (y < bmp.height) {
            val sh = minOf(MAXH, bmp.height - y)
            counter[0]++
            val page = pdf.startPage(PdfDocument.PageInfo.Builder(bmp.width, sh, counter[0]).create())
            page.canvas.drawBitmap(bmp, Rect(0, y, bmp.width, y + sh), Rect(0, 0, bmp.width, sh), null)
            pdf.finishPage(page)
            y += sh
        }
    }

    /** شوێنی پاشەکەوتکردن دەگەڕێنێتەوە، یان null ئەگەر سەرکەوتوو نەبوو */
    private fun savePdf(act: Activity, pdf: PdfDocument, fileName: String): String? {
        return try {
            if (Build.VERSION.SDK_INT >= 29) {
                val cv = ContentValues()
                cv.put(MediaStore.Downloads.DISPLAY_NAME, fileName)
                cv.put(MediaStore.Downloads.MIME_TYPE, "application/pdf")
                cv.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/KurdishManhwa")
                val uri = act.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv) ?: return null
                try {
                    val os = act.contentResolver.openOutputStream(uri) ?: throw java.io.IOException("no stream")
                    os.use { pdf.writeTo(it) }
                } catch (e: Throwable) {
                    act.contentResolver.delete(uri, null, null)
                    throw e
                }
                "Downloads/KurdishManhwa"
            } else {
                val d = File(act.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "KurdishManhwa")
                d.mkdirs()
                FileOutputStream(File(d, fileName)).use { pdf.writeTo(it) }
                d.absolutePath
            }
        } catch (e: Throwable) {
            null
        }
    }

    /** وێنەکان یەک یەک وەردەگرێت؛ چاپتەری درێژ دەکات بە چەند بەشێک بۆ ئەوەی میمۆری پڕ نەبێت */
    private class Writer(val act: Activity, val name: String) {
        private var pdf = PdfDocument()
        private val counter = intArrayOf(0)
        private var pixels = 0L
        private var parts = 0
        var where: String? = null
        var failed = false

        fun add(bmp: Bitmap) {
            val px = bmp.width.toLong() * bmp.height
            if (counter[0] > 0 && pixels + px > PART_PIXELS) flush(false)
            addPages(pdf, bmp, counter)
            pixels += px
            bmp.recycle()
        }

        private fun flush(last: Boolean) {
            if (counter[0] > 0) {
                parts++
                val suffix = if (last && parts == 1) "" else " - " + parts
                val w = savePdf(act, pdf, safeName(name) + suffix + ".pdf")
                if (w == null) failed = true else where = w
            }
            pdf.close()
            if (!last) {
                pdf = PdfDocument()
                counter[0] = 0
                pixels = 0L
            }
        }

        fun finish(p: Prog, missing: Int, total: Int, crashed: Boolean) {
            if (!crashed) {
                try { flush(true) } catch (e: Throwable) { failed = true }
            } else {
                try { pdf.close() } catch (e: Throwable) { }
            }
            val msg = when {
                crashed || failed -> "✗ PDF تەواو نەبوو (لەوانەیە میمۆری یان شوێن پڕ بێت)"
                where == null -> "PDF دروست نەکرا: هیچ وێنەیەک نەهات"
                else -> {
                    val head = if (missing > 0) "⚠ " + missing + " وێنە لە " + total + " وێنە نەهاتن، PDF ناتەواوە" else "✓ PDF پاشەکەوت کرا"
                    head + (if (parts > 1) " (" + parts + " بەش)" else "") + ":\n" + where
                }
            }
            Net.ui.post {
                try { p.dlg.dismiss() } catch (e: Throwable) { }
                Toast.makeText(act, msg, Toast.LENGTH_LONG).show()
            }
        }
    }

    /** چاپتەری وەرگێڕدراو (دەقی کوردی لەسەر وێنەکان) دەکات بە PDF */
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
        val r = ratio
        val rf = ref
        val uag = ua
        val cm = CookieManager.getInstance()
        val cookies = list.map { cm.getCookie(it.src) }
        val p = prog(act, "...")
        Net.io.execute {
            val out = Writer(act, title)
            var missing = 0
            var crashed = false
            try {
                for ((i, img) in list.withIndex()) {
                    Net.ui.post { p.tv.text = "وێنە " + (i + 1) + " / " + list.size }
                    // ئەگەر دانەبەزی جارێکی تر هەوڵ دەدات
                    val bytes = Chapter.fetch(img.src, rf, uag, cookies[i])
                        ?: Chapter.fetch(img.src, rf, uag, cookies[i])
                    val bmp = if (bytes == null) null else decode(bytes, 800)
                    if (bmp == null) {
                        missing++
                        continue
                    }
                    val canvas = Canvas(bmp)
                    drawStrokes(canvas, loadStrokes(act, img.src), bmp.width.toFloat())
                    drawItems(act, canvas, bmp.width, img, r, its)
                    out.add(bmp)
                }
            } catch (e: Throwable) {
                crashed = true
            }
            out.finish(p, missing, list.size, crashed)
        }
    }

    private fun drawItems(act: Activity, c: Canvas, bw: Int, img: Chapter.Img, r: Float, items: List<ChItem>) {
        val wPx = img.w * r
        if (wPx <= 0f) return
        val s = bw / wPx
        val l0 = img.x * r
        val t0 = img.y * r
        val paint = Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG)
        val tf = Fonts.get(act)
        for (ci in items) {
            val tr = ci.tr ?: continue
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
            drawText(c, text, tf, l, t, w, h, ci, s)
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
    if not os.path.exists(web) or not os.path.exists(chap):
        log("WARNING admin features SKIPPED (Web.kt / Chapter.kt missing)")
        return

    # ---- ئەدمین: یان هەمووی زیاد دەبێت یان هیچی (بۆ ئەوەی بیڵد نەشکێت)
    saved = {p: read(p) for p in (web, chap) if os.path.exists(p)}
    results = []

    def need(*args):
        results.append(insert_before(*args))

    need(chap, "var gem = false", ["var locked = false"], "var locked")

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
            "val wBtn = Ui.button(act, \"🖌 سپیکردنەوە\", false) { Admin.openPaint(act, web.scrollY + web.height / 2, chItems) { chSync() } }",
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
    need(web, "if (chItems.isEmpty()) return", ["Admin.syncPaint(act, chOverlay, web.scrollX, web.scrollY)"], "Admin.syncPaint(")
    need(web, "ci.view = v", ["Admin.hook(act, v, ci) { chSync() } // admin-sync"], "// admin-sync")
    need(web, "if (!loaded) {", ["adminShow() // admin-onshown"], "// admin-onshown")
    need(
        web, "chImgTotal = arr.length()",
        ["Admin.imgs.clear(); Admin.ratio = ratio; Admin.ref = ref; Admin.ua = ua"],
        "Admin.imgs.clear()",
    )
    need(web, "Chapter.workers.execute {", ["Admin.imgs.add(img)"], "Admin.imgs.add(")
    need(web, "if (!gem && ci.gem) return", ["if (ci.locked) return"], "ci.locked")

    if not all(results):
        for p, text in saved.items():
            write(p, text)
        log("WARNING admin features SKIPPED (an anchor is missing, see above)")
        return
    write(BASE + "/Admin.kt", ADMIN_KT)
    log("wrote Admin.kt")


main()
