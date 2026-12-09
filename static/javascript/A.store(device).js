/* ================= بصمة الجهاز (حماية من التكرار) =================
   الهدف: السيرفر يعرف الجهاز ده حتى لو الزائر مسح الكوكيز أو فتح وضع التخفي.
   بنجمع صفات ثابتة نسبياً (المتصفح، النظام، الشاشة، اللغة، التوقيت، الكانفس، كارت
   الشاشة) في نص واحد، وبنحوّله hash واحد، وبنحطه في كوكي صغيرة "astore_fp".
   السيرفر بيقارن البصمة كاملة — مش صفة واحدة — عشان جهازين مختلفين مايتلخبطوش.

   ملاحظات:
   - مفيش أي طلب زيادة على السيرفر: البصمة بتتحسب مرة في المتصفح وبتتكتب كوكي بس.
   - الكانفس والـGPU ممكن يكونوا مش متاحين (متصفح قديم/إعدادات خصوصية) — بنكمل
     بالباقي، والبصمة بتفضل ثابتة على نفس الجهاز.
   - مبنبعتش أي حاجة لطرف تالت، ومفيش أي بيانات شخصية.
*/
(() => {
  "use strict";

  const NAME = "astore_fp";
  const DAYS = 730;
  const VALID = /^[0-9a-f]{16,64}$/;

  const readCookie = (name) => {
    const m = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
    return m ? decodeURIComponent(m[1]) : "";
  };

  // أهم سطر في الملف: لو البصمة متحفوظة من زيارة قديمة، مفيش أي شغل خالص —
  // لا كانفس ولا WebGL ولا hash. التكلفة على كل صفحة بعد كده = قراءة كوكي بس.
  // (الكوكي بتتمسح مع الكوكيز التانية، فساعتها بنحسبها تاني — وده بالظبط الوقت
  // اللي محتاجينها فيه.)
  const saved = readCookie(NAME);
  if (saved && VALID.test(saved)) return;

  // بصمة رسم الكانفس: نفس الجهاز + نفس المتصفح = نفس الناتج
  const canvasHash = () => {
    try {
      const c = document.createElement("canvas");
      c.width = 240;
      c.height = 60;
      const x = c.getContext("2d");
      if (!x) return "no-canvas";
      x.textBaseline = "top";
      x.font = "16px Arial";
      x.fillStyle = "#f60";
      x.fillRect(0, 0, 120, 24);
      x.fillStyle = "#069";
      x.fillText("A STORE fp 123", 2, 6);
      x.fillStyle = "rgba(102,204,0,0.7)";
      x.fillText("A STORE fp 123", 4, 18);
      x.beginPath();
      x.arc(60, 30, 20, 0, Math.PI * 2);
      x.stroke();
      return c.toDataURL().slice(-120);
    } catch (e) {
      return "canvas-error";
    }
  };

  // اسم كارت الشاشة (أو نسخة الريندرر) — بيفرق كتير بين الأجهزة
  const gpu = () => {
    try {
      const c = document.createElement("canvas");
      const gl = c.getContext("webgl") || c.getContext("experimental-webgl");
      if (!gl) return "no-webgl";
      const dbg = gl.getExtension("WEBGL_debug_renderer_info");
      const v = dbg
        ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL)
        : gl.getParameter(gl.RENDERER);
      return String(v || "").slice(0, 96);
    } catch (e) {
      return "webgl-error";
    }
  };

  const tz = () => {
    try {
      return (Intl.DateTimeFormat().resolvedOptions() || {}).timeZone || "";
    } catch (e) {
      return "";
    }
  };

  // بديل SHA-256 لما crypto.subtle مش متاح (http مش آمن): FNV-1a مرتين بمفتاحين
  const fallback = (s) => {
    let h1 = 0x811c9dc5;
    let h2 = 0x9e3779b9;
    for (let i = 0; i < s.length; i += 1) {
      const c = s.charCodeAt(i);
      h1 = Math.imul(h1 ^ c, 0x01000193) >>> 0;
      h2 = Math.imul(h2 ^ c, 0x85ebca6b) >>> 0;
    }
    return (
      ("00000000" + h1.toString(16)).slice(-8) +
      ("00000000" + h2.toString(16)).slice(-8)
    );
  };

  const toHex = (buf) =>
    Array.from(new Uint8Array(buf))
      .map((b) => ("0" + b.toString(16)).slice(-2))
      .join("");

  const save = (value) => {
    try {
      if (!value || value === readCookie(NAME)) return;
      const secure = location.protocol === "https:" ? "; Secure" : "";
      document.cookie =
        NAME + "=" + value + "; path=/; max-age=" + DAYS * 86400 + "; SameSite=Lax" + secure;
    } catch (e) {
      /* الكوكي مقفولة في المتصفح: بنكمل عادي، حماية الـIP شغالة */
    }
  };

  const compute = () => {
    try {
      const parts = [
        navigator.userAgent || "",
        navigator.platform || "",
        navigator.language || "",
        (navigator.languages || []).join(","),
        navigator.hardwareConcurrency || 0,
        navigator.deviceMemory || 0,
        navigator.maxTouchPoints || 0,
        screen.width || 0,
        screen.height || 0,
        screen.availWidth || 0,
        screen.availHeight || 0,
        screen.colorDepth || 0,
        window.devicePixelRatio || 1,
        new Date().getTimezoneOffset(),
        tz(),
        canvasHash(),
        gpu(),
      ].join("|");
      const subtle = window.crypto && window.crypto.subtle;
      if (subtle && window.isSecureContext && window.TextEncoder) {
        subtle
          .digest("SHA-256", new TextEncoder().encode(parts))
          .then((buf) => save(toHex(buf).slice(0, 32)))
          .catch(() => save(fallback(parts)));
      } else {
        save(fallback(parts));
      }
    } catch (e) {
      /* أي مشكلة هنا مالهاش أي تأثير على المتجر */
    }
  };

  // بنحسبها بعد ما الصفحة تخلص تحميل، عشان الشغل ده (كانفس + hash) مايتعارضش
  // مع رسم الصفحة ولا يأثر على سرعتها. بتحصل مرة واحدة بس في عمر المتصفح.
  const later = () => {
    if (window.requestIdleCallback) {
      window.requestIdleCallback(compute, { timeout: 2000 });
    } else {
      window.setTimeout(compute, 200);
    }
  };
  if (document.readyState === "complete") later();
  else window.addEventListener("load", later, { once: true });
})();
