"use strict";
const Study = (() => {
  const fmt = (t) => {
    let n = Math.max(0, Math.floor(t || 0));
    return (n >= 3600 ? [Math.floor(n / 3600)] : [])
      .concat([Math.floor(n / 60) % 60, n % 60])
      .map((x) => String(x).padStart(2, "0"))
      .join(":");
  };
  const clean = (s) =>
    s
      .toLowerCase()
      .replace(/[’']/g, "")
      .replace(/[^a-z0-9]+/g, " ")
      .trim();
  function readId(s) {
    s = s.trim();
    if (/^[\w-]{11}$/.test(s)) return s;
    try {
      const u = new URL(s);
      if (!["https:", "http:"].includes(u.protocol)) return null;
      const id =
        u.hostname === "youtu.be"
          ? u.pathname.split("/")[1]
          : ["youtube.com", "www.youtube.com", "m.youtube.com"].includes(
                u.hostname,
              )
            ? u.pathname === "/watch"
              ? u.searchParams.get("v")
              : u.pathname.match(/^\/(?:live|embed|shorts)\/([\w-]{11})/)?.[1]
            : "";
      return id && /^[\w-]{11}$/.test(id) ? id : null;
    } catch {
      return null;
    }
  }
  function parseTime(text) {
    text = text.trim();
    if (!/^(?:\d+:){0,2}\d+$/.test(text)) return null;
    const nums = text.split(":").map(Number);
    if (nums.slice(1).some((n) => n > 59)) return null;
    const time = nums.reduce((a, b) => a * 60 + b, 0);
    return time <= 86400 ? time : null;
  }
  function parse(text) {
    const seconds = (s) =>
      s
        .replace(",", ".")
        .split(":")
        .reduce((a, b) => 60 * a + Number(b), 0);
    if (text.trim().startsWith("[")) {
      const rows = JSON.parse(text);
      if (!Array.isArray(rows) || !rows.length || rows.length > 5000)
        throw Error("Use a transcript JSON array with 1 to 5,000 captions.");
      return rows
        .map((r) => {
          const [a, b, t] = Array.isArray(r)
            ? r
            : [r.start_time, r.end_time, r.text];
          if (
            !Number.isFinite(a) ||
            !Number.isFinite(b) ||
            a < 0 ||
            b <= a ||
            b > 86400 ||
            typeof t !== "string" ||
            !t.trim()
          )
            throw Error("Check start_time, end_time and text in your JSON.");
          return [a, b, t.trim()];
        })
        .sort((a, b) => a[0] - b[0]);
    }
    const out = [];
    for (const paragraph of text.trim().split(/\r?\n\s*\r?\n/)) {
      const lines = paragraph.split(/\r?\n/),
        i = lines.findIndex((l) => l.includes("-->"));
      if (i === -1) continue;
      const match = lines[i].match(
        /((?:\d+:)?\d{2}:\d{2}[.,]\d+)\s*-->\s*((?:\d+:)?\d{2}:\d{2}[.,]\d+)/,
      );
      if (!match) continue;
      const start = seconds(match[1]),
        end = seconds(match[2]),
        caption = lines
          .slice(i + 1)
          .join(" ")
          .replace(/<[^>]{0,100}>/g, "")
          .trim();
      if (caption && start >= 0 && start < end && end <= 86400)
        out.push([start, end, caption]);
    }
    if (!out.length || out.length > 5000)
      throw Error("Use a valid SRT or VTT file with 1–5,000 caption lines.");
    return out.sort((a, b) => a[0] - b[0]);
  }
  return { fmt, readId, parse, clean, parseTime };
})();
if (typeof module !== "undefined") module.exports = Study;
