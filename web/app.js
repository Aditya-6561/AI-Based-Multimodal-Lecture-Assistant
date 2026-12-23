"use strict";
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const { fmt, clean } = Study;
const paths = {
  help: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 5 2.3c-1 1-2 1.1-2 2.7 M12 17h.01",
  books: "M3 4v16M7 4v16M11 6v14M15 4l6 15",
  down: "m6 9 6 6 6-6",
  external:
    "M14 4h6v6 M20 4 10 14 M10 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-5",
  expand: "M3 9V4h5m8 0h5v5m0 6v5h-5M8 20H3v-5",
  image:
    "M4 3h16q1.5 0 1.5 2v14q0 2-2 2H4q-2 0-2-2V5q0-2 2-2 M2 17l5-5 4 4 5-7 5 6 M9 8a1.6 1.6 0 1 1-3.2 0 1.6 1.6 0 1 1 3.2 0",
  lines: "M4 5h16M4 10h12M4 15h16M4 20h8",
  nodes:
    "M7 5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M7 5h10a4 4 0 0 1 0 8H7a3 3 0 0 0 0 6h10m5 0a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0",
  search: "M17.5 10.5a7 7 0 1 1-14 0 7 7 0 0 1 14 0M16 16l5 5",
  restart: "M3 4v6h6 M3.5 10a9 9 0 1 1 1.3 7",
  spark:
    "M10 3c1.2 6.8 2 7.7 8 9-6 1.3-6.8 2.3-8 9-1.3-6.7-2-7.7-8-9 6-1.3 6.7-2.2 8-9ZM19 2v6m-3-3h6m-2 12v4m-2-2h4",
  clock: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2",
  paperclip:
    "m20 12-8.5 8.5a5.6 5.6 0 0 1-8-8L13 3a3.8 3.8 0 0 1 5.5 5.4l-9.3 9.4a2.1 2.1 0 0 1-3-3l8.5-8.5",
  send: "M21 3 3 10l8 3 3 8 7-18ZM11 13 21 3",
  x: "m6 6 12 12M6 18 18 6",
  copy: "M9 8h10q2 0 2 2v10q0 1.5-2 1.5H9q-1.5 0-1.5-1.5V10Q7.5 8 9 8ZM16 4V3H4q-1 0-1 1v12h1",
  check: "m4 12 5 5L20 6",
};
function icon(name) {
  const i = document.createElement("i");
  i.setAttribute("aria-hidden", "true");
  const art =
    name === "youtube"
      ? '<rect x="1" y="4" width="22" height="16" rx="5" fill="currentColor" stroke="none"/><path fill="white" stroke="none" d="M10 8v8l6-4z"/>'
      : name === "play"
        ? '<path fill="currentColor" stroke="none" d="M6 4q0-1.6 1.6-.8l13 7.7q1.4 1.1 0 2.2l-13 7.7Q6 21.6 6 20Z"/>'
        : '<path d="' + paths[name] + '"/>';
  i.innerHTML =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' +
    art +
    "</svg>";
  return i;
}
$$("[data-icon]").forEach((i) => i.replaceWith(icon(i.dataset.icon)));
function el(tag, cls = "", text = "") {
  const e = document.createElement(tag);
  e.className = cls;
  e.textContent = text;
  return e;
}
function btn(label, cls, fn) {
  const b = el("button", cls, label);
  b.type = "button";
  b.onclick = fn;
  return b;
}
const action = (name) => $('[data-act="' + name + '"]');
const modal = $("#modal"),
  body = $("#modalBody"),
  dialogue = $("#dialogue"),
  trans = $("#transcript"),
  q = $("#question");
let lectures = [],
  lesson,
  mode = "connecting",
  seconds = 0,
  attached = null,
  history = [],
  pin = true,
  board = false,
  controller,
  epoch = 0,
  videoWindow,
  tick,
  toastId;
function notify(text) {
  clearTimeout(toastId);
  $("#toast").hidden = false;
  $("#toast").textContent = text;
  toastId = setTimeout(() => ($("#toast").hidden = true), 4100);
}
function show(title, wide = false) {
  $("#modalTitle").textContent = title;
  body.replaceChildren();
  modal.classList.toggle("wide", wide);
  if (!modal.open) modal.showModal();
}
const close = () => modal.close();
modal.addEventListener("click", (e) => {
  if (e.target === modal) {
    const r = modal.getBoundingClientRect();
    if (
      e.clientX < r.left ||
      e.clientX > r.right ||
      e.clientY < r.top ||
      e.clientY > r.bottom
    )
      close();
  }
});

const live = () => mode === "gemini";
const ytUrl = (t = seconds) =>
  "https://www.youtube.com/watch?v=" + lesson.id + "&t=" + Math.floor(t) + "s";
function help() {
  show("How it works");
  const lines = live()
    ? [
        [
          "Live lecture chat",
          "The Python chain uses Gemini to interpret your question, chat history and optional screenshot. It combines FAISS, BM25, a cross-encoder and captions near the pinned time.",
        ],
        [
          "Your data",
          "Questions, recent messages, relevant captions and attached images are sent to Gemini. Avoid sensitive content. Uploaded screenshots are removed from the server after each request. Answers can contain errors.",
        ],
      ]
    : [
        [
          "Transcript search",
          "Your Python server is running with local MiniLM embeddings, FAISS, BM25 and a cross-encoder. Free-text questions return transcript excerpts. Add the server’s Gemini secret for generated answers and screenshot analysis.",
        ],
      ];
  lines.push([
    "Ask about a photo",
    "Use Upload or paste a screenshot. For a photo of a question, you can leave the message blank. Select the clock to enter a time like 10:06 or ask about the whole lecture. Remove an image when changing topics.",
  ]);
  lines.push([
    "Check a source",
    "Select a timestamp to play that section or open it on YouTube. Automatic captions can contain transcription errors.",
  ]);
  lines.forEach(([h, p]) => body.append(el("h3", "", h), el("p", "", p)));
}
async function api(path, payload, signal) {
  const r = await fetch("/api/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!r.headers.get("content-type")?.includes("json"))
    throw Error("The Python server did not respond. Try a sample lecture.");
  const data = await r.json();
  if (!r.ok) throw Error(data.detail || "Request failed. Please try again.");
  return data;
}
function library() {
  show("Open a lecture");
  for (const l of lectures) {
    const b = btn("", "choice", () => {
      close();
      if (l !== lesson) load(l);
    });
    if (l.image) {
      const img = el("img");
      img.alt = "";
      img.src = l.image;
      b.append(img);
    }
    const t = el("div", "", l.title);
    t.append(
      el(
        "span",
        "fine",
        (l.author || "YouTube") + " · " + fmt(l.captions.at(-1)[1]),
      ),
    );
    b.append(t);
    if (l === lesson) b.append(icon("check"));
    body.append(b);
  }
  const f = el("form");
  f.innerHTML =
    '<label for="link" class="fine">YouTube link</label><input id="link" class="field" type="text" maxlength="1024" placeholder="https://www.youtube.com/watch?v=…" required><label class="fine" for="captions"></label><input type="file" class="field" id="captions" accept=".srt,.vtt,.json"><p class="warning" role="alert"></p><button class="primary" type="submit">Open lecture</button>';
  f.querySelector("label[for=captions]").textContent =
    "Optional captions · SRT, VTT or transcript JSON. Use if YouTube blocks automatic captions.";
  body.prepend(f);
  f.after(el("h3", "", "Available lectures"));
  $("#link").focus();
  f.onsubmit = async (e) => {
    e.preventDefault();
    const id = Study.readId($("#link").value),
      file = $("#captions").files[0],
      sub = f.querySelector("[type=submit]"),
      error = f.querySelector(".warning");
    if (!id) {
      error.textContent = "Enter a valid YouTube video link.";
      return;
    }
    const old = lectures.find((l) => l.id === id && !l.uploaded);
    if (old && !file) {
      close();
      if (old !== lesson) load(old);
      return;
    }
    sub.disabled = true;
    sub.textContent = "Opening lecture…";
    error.textContent = "";
    try {
      if (file && file.size > 700000)
        throw Error("Choose a caption file under 700 KB.");
      const captions = file
        ? Study.parse(await file.text())
        : (
            await api(
              "lecture",
              { youtube_url: id },
              AbortSignal.timeout(120000),
            )
          ).captions;
      if (!modal.open || !f.isConnected) return;
      const entry = {
        id,
        title: file
          ? file.name.replace(/\.(srt|vtt|json)$/i, "")
          : "YouTube · " + id,
        author: "YouTube",
        uploaded: !!file,
        captions,
        questions: ["Summarize this lecture", "Explain the key idea here"],
      };
      lectures.push(entry);
      close();
      load(entry);
    } catch (ex) {
      error.textContent = ex.message;
    } finally {
      sub.disabled = false;
      sub.textContent = "Open lecture";
    }
  };
}
function clearVideo() {
  clearInterval(tick);
  videoWindow = null;
  $("#video").replaceChildren();
  $("#video").hidden = true;
  $("#still").hidden = false;
  action("play").disabled = false;
}
function playerMsg(func, args = []) {
  if (videoWindow)
    videoWindow.postMessage(
      JSON.stringify({ event: "command", func, args }),
      "https://www.youtube-nocookie.com",
    );
}
function play() {
  if (videoWindow) {
    playerMsg("playVideo");
    return;
  }
  $("#video").hidden = false;
  $("#still").hidden = true;
  const frame = el("iframe");
  frame.title = "YouTube · " + lesson.title;
  frame.src =
    "https://www.youtube-nocookie.com/embed/" +
    lesson.id +
    "?autoplay=1&playsinline=1&enablejsapi=1&rel=0&start=" +
    Math.floor(seconds) +
    "&origin=" +
    encodeURIComponent(location.origin);
  frame.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
  frame.allowFullscreen = true;
  $("#video").append(frame);
  videoWindow = frame.contentWindow;
  let count = 0;
  tick = setInterval(() => {
    if (++count > 20) {
      clearInterval(tick);
      return;
    }
    videoWindow?.postMessage(
      '{"event":"listening","id":1}',
      "https://www.youtube-nocookie.com",
    );
  }, 400);
}
window.addEventListener("message", (e) => {
  if (
    !videoWindow ||
    e.source !== videoWindow ||
    e.origin !== "https://www.youtube-nocookie.com"
  )
    return;
  let msg;
  try {
    msg = JSON.parse(e.data);
  } catch {
    return;
  }
  if (
    typeof msg.info?.currentTime === "number" &&
    msg.info.currentTime >= 0 &&
    msg.info.playerState !== -1
  ) {
    clearInterval(tick);
    setTime(msg.info.currentTime, true);
    if (
      board &&
      fixedTime === null &&
      Math.abs(seconds - lesson.boardTime) > 3
    ) {
      board = false;
      syncAttach();
    }
  }
  if (msg.event === "onError")
    notify("Playback unavailable here. Use the YouTube link above the player.");
});
function setTime(t, auto = false) {
  seconds = Math.min(Number($("#time").max), Math.max(0, t));
  $("#elapsed").textContent = fmt(seconds);
  $("#time").value = Math.floor(seconds);
  $("#time").style.setProperty(
    "--at",
    (seconds / Number($("#time").max)) * 100 + "%",
  );
  $("#youtube").href = ytUrl();
  $("#timePin span").textContent = pin ? fmt(fixedTime ?? seconds) : "Time";
  const cues = [...trans.children].filter((x) => x.hasAttribute("data-start"));
  const active =
    cues.findLast((c) => Number(c.dataset.start) <= seconds) || cues[0];
  if (!active) return;
  const current = trans.querySelector(".active");
  if (current !== active) {
    current?.classList.remove("active");
    active.classList.add("active");
  }
  if ((!auto || current !== active) && !$("#find").value) {
    const r = active.getBoundingClientRect(),
      parent = trans.getBoundingClientRect();
    trans.scrollTop +=
      r.top - parent.top - Math.max(8, (parent.height - r.height) * 0.38);
  }
}
function seek(t, watch = true) {
  setTime(t);
  if (videoWindow) {
    playerMsg("seekTo", [Math.floor(t), true]);
    if (watch) playerMsg("playVideo");
  } else if (watch) play();
  if (watch && window.innerWidth <= 900)
    $("#media").scrollIntoView({ block: "start", behavior: "smooth" });
  if (live() && board && Math.abs(t - lesson.boardTime) > 3) {
    board = false;
    syncAttach();
  }
}
function showBoard() {
  if (!lesson.image) return;
  fixedTime = null;
  pin = true;
  clearVideo();
  setTime(lesson.boardTime);
  board = live();
  attached = null;
  syncAttach();
}
function renderCaptions() {
  const filter = clean($("#find").value);
  trans.replaceChildren();
  const captions = lesson.captions;
  for (let i = 0; i < captions.length; i += 3) {
    const group = captions.slice(i, i + 3),
      time = group[0][0],
      text = group.map((s) => s[2]).join(" ");
    if (filter && !clean(text).includes(filter)) continue;
    const b = btn("", "cue", () => seek(time));
    b.dataset.start = Math.floor(time);
    b.append(el("span", "tc", fmt(time)), el("span", "", text));
    trans.append(b);
  }
  if (!trans.children.length)
    trans.append(el("p", "muted", "No matching captions."));
  trans.scrollTop = 0;
  setTime(seconds);
}
function link(t, inline = false) {
  const b = el("a", "cite" + (inline ? " inline" : ""), fmt(t));
  b.href = ytUrl(t);
  b.target = "_blank";
  b.rel = "noopener";
  b.onclick = (e) => {
    if (!e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey) {
      e.preventDefault();
      seek(t);
    }
  };
  b.prepend(icon("play"));
  b.title = "Play from " + fmt(t);
  return b;
}
function format(parent, str, sources = []) {
  // Only our own source metadata can produce clickable links.
  const parts = str.split(
    /(\*\*[^*\n]{1,350}\*\*|\[Source \d+ — [\d:]+\]\([^)\n]+\))/g,
  );
  for (const part of parts) {
    const n = part.match(/^\[Source (\d+) — /),
      source = n && sources.find((s) => s.source_number === Number(n[1]));
    if (source) parent.append(link(source.start_time, true));
    else if (part.startsWith("**") && part.endsWith("**"))
      parent.append(el("strong", "", part.slice(2, -2)));
    else parent.append(document.createTextNode(part));
  }
}
function trace(box, query, evidence) {
  if (!evidence?.length) return;
  const details = el("details"),
    s = el("summary", "", "Retrieval details");
  s.append(icon("down"));
  details.append(s);
  const inside = el("div", "trace");
  inside.append(
    el("strong", "", "Search query"),
    el("p", "", query),
    el("div", "fine", "Passages retrieved before generation"),
  );
  for (const d of evidence)
    inside.append(
      btn(
        fmt(d.start_time) +
          " – " +
          fmt(d.end_time) +
          " · " +
          (d.type === "temporal" ? "Time window" : "Hybrid search"),
        " ",
        () => seek(d.start_time),
      ),
    );
  details.append(inside);
  box.append(details);
}
function newTurn(text, context, isShot = false) {
  const t = el("div", "turn"),
    user = el("div", "question");
  if (context != null || isShot) {
    const m = el("div", "qMeta");
    m.append(
      icon(isShot ? "image" : "clock"),
      document.createTextNode(
        [isShot ? "Screenshot" : "", context != null ? fmt(context) : ""]
          .filter(Boolean)
          .join(" · "),
      ),
    );
    user.append(m);
  }
  user.append(el("div", "", text));
  const title = el("div", "replyTitle"),
    brand = el("img");
  brand.src = "icon.svg";
  brand.alt = "";
  const a = el("div", "answer");
  const copy = btn("", "round", async () => {
    try {
      await navigator.clipboard.writeText(a.innerText);
      notify("Answer copied");
    } catch {
      notify("Select the answer text to copy it.");
    }
  });
  copy.append(icon("copy"));
  copy.title = "Copy answer";
  copy.setAttribute("aria-label", copy.title);
  title.append(brand, document.createTextNode("Lecture Assistant"), copy);
  t.append(user, title, a);
  dialogue.append(t);
  return { t, a };
}
function scrollTurn(t) {
  dialogue.scrollTop +=
    t.getBoundingClientRect().top - dialogue.getBoundingClientRect().top - 15;
}
function addRefs(a, refs, label = "Sources") {
  if (!refs.length) return;
  const line = el("div", "refs");
  line.append(el("span", "refsLabel", label));
  for (const ref of [...new Set(refs)]) line.append(link(ref));
  a.append(line);
}
function remember(question, answer) {
  history.push({ question, answer: answer.slice(0, 1800) });
  history = history.slice(-5);
}
function suggest() {
  const list = $("#suggestions");
  list.replaceChildren();
  const questions = lesson.questions.filter(
    (v) => !history.some((t) => t.question === v),
  );
  for (const v of questions.slice(0, 2))
    list.append(btn(v, "suggest", () => ask(v)));
  if (questions.length > 2) {
    const more = btn("•••", "suggest more", () => {
      show("Questions to try");
      for (const v of lesson.questions)
        body.append(
          btn(v, "choice", () => {
            close();
            ask(v);
          }),
        );
    });
    more.setAttribute("aria-label", "More questions");
    list.append(more);
  }
}
let fixedTime = null;
function editTime() {
  show("Question timestamp");
  const f = el("form");
  f.innerHTML =
    '<label for="stamp" class="fine">Enter seconds, mm:ss or hh:mm:ss</label><input id="stamp" class="field" maxlength="10" required placeholder="10:06"><p class="warning" role="alert"></p><button class="primary" type="submit">Pin time</button>';
  body.append(f);
  $("#stamp").value = fmt(fixedTime ?? seconds);
  $("#stamp").select();
  f.onsubmit = (e) => {
    e.preventDefault();
    const at = Study.parseTime($("#stamp").value);
    if (at === null || at > Number($("#time").max)) {
      f.querySelector(".warning").textContent =
        "Enter a time within the lecture.";
      return;
    }
    pin = true;
    fixedTime = at;
    close();
    seek(at, false);
    syncAttach();
  };
  body.append(
    btn("Follow the video player", "choice", () => {
      pin = true;
      fixedTime = null;
      syncAttach();
      close();
    }),
    btn("Ask about the whole lecture", "choice", () => {
      pin = false;
      fixedTime = null;
      syncAttach();
      close();
    }),
  );
}
function syncAttach() {
  $("#timePin span").textContent = pin ? fmt(fixedTime ?? seconds) : "Time";
  $("#filePreview").hidden = !attached;
  if (attached) {
    $("#filePreview img").src = attached.data;
    $("#filePreview span").textContent = attached.name;
  } else $("#filePreview img").removeAttribute("src");
  $("#boardPin").setAttribute("aria-pressed", String(board));
  $("#timePin").setAttribute("aria-pressed", String(pin));
}
async function upload(file) {
  if (!file || !live()) return;
  if (
    file.size > 18000000 ||
    !["image/png", "image/jpeg", "image/webp"].includes(file.type)
  )
    return notify("Choose a PNG, WebP or JPEG under 18 MB.");
  const reader = new FileReader(),
    version = epoch;
  reader.onload = () => {
    if (epoch !== version) return;
    board = false;
    attached = { data: reader.result, name: file.name };
    syncAttach();
    q.focus();
  };
  reader.onerror = () => notify("That image could not be opened.");
  if (typeof createImageBitmap === "function") {
    try {
      const bitmap = await createImageBitmap(file);
      if (Math.max(bitmap.width, bitmap.height) > 1800 || file.size > 3000000) {
        const canvas = document.createElement("canvas");
        const scale = Math.min(1, 1800 / Math.max(bitmap.width, bitmap.height));
        canvas.width = Math.max(1, Math.round(bitmap.width * scale));
        canvas.height = Math.max(1, Math.round(bitmap.height * scale));
        const ctx = canvas.getContext("2d");
        ctx.fillStyle = "#fff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        bitmap.close();
        const small = await new Promise((resolve) =>
          canvas.toBlob(resolve, "image/jpeg", 0.88),
        );
        if (!small || small.size > 3000000)
          return notify("Try cropping your photo to the question.");
        reader.readAsDataURL(small);
        return;
      }
      bitmap.close();
    } catch {
      return notify("Could not read that image. Try PNG, JPEG or WebP.");
    }
  }
  reader.readAsDataURL(file);
}
function unbusy() {
  controller = null;
  $("#send").disabled = false;
  $("#send").replaceChildren(icon("send"));
  $("#send").setAttribute("aria-label", "Send question");
}
async function ask(text) {
  const question =
    text.trim() ||
    (attached
      ? "Read the question in this photo and answer it using the lecture. Explain the steps and cite the relevant timestamps."
      : "");
  if (!question) {
    q.focus();
    return;
  }
  if (controller) return;
  q.value = "";
  q.style.height = "";
  dialogue.querySelector(".intro")?.remove();
  const { t, a } = newTurn(
    question,
    pin ? (fixedTime ?? seconds) : null,
    !!attached || board,
  );
  const status = el(
    "p",
    "loading",
    live() ? "Reading lecture context…" : "Searching the transcript…",
  );
  a.append(status);
  scrollTurn(t);
  const version = epoch;
  controller = new AbortController();
  $("#send").disabled = true;
  $("#send").textContent = "…";
  const timeout = setTimeout(() => controller?.abort(), 145000);
  try {
    const data = await api(
      "ask",
      {
        youtube_url: lesson.id,
        question,
        timestamp: pin ? (fixedTime ?? seconds) : null,
        captions: lesson.uploaded ? lesson.captions : null,
        history,
        image: attached?.data || null,
        board,
      },
      controller.signal,
    );
    if (version !== epoch) return;
    status.remove();
    const p = el("div", "entry");
    format(p, data.answer.split("\n\n### Lecture References")[0], data.sources);
    a.append(p);
    if (data.sources.length)
      addRefs(
        a,
        data.sources.map((s) => s.start_time),
      );
    else
      addRefs(
        a,
        data.evidence.slice(0, 3).map((d) => d.start_time),
        "Related passages",
      );
    trace(a, data.retrieval_query, data.evidence);
    remember(question, data.memory_answer);
    suggest();
  } catch (e) {
    if (version === epoch) {
      status.textContent =
        e.name === "AbortError" ? "Request timed out. Try again." : e.message;
      a.append(
        btn("Retry", "suggest", () => {
          t.remove();
          ask(question);
        }),
      );
    }
  } finally {
    clearTimeout(timeout);
    if (version === epoch) {
      unbusy();
      scrollTurn(t);
    }
  }
}
function reset() {
  controller?.abort();
  unbusy();
  epoch++;
  history = [];
  fixedTime = null;
  attached = null;
  pin = !!lesson.image;
  board = live() && !!lesson.image && !$("#still").hidden;
  q.value = "";
  q.style.height = "";
  dialogue.replaceChildren();
  syncAttach();
  const intro = el("div", "intro");
  const mark = el("div", "mark");
  mark.append(icon("spark"));
  intro.append(
    mark,
    el(
      "h2",
      "",
      live() ? "What would you like to understand?" : "Search this lecture",
    ),
    el(
      "p",
      "",
      live()
        ? "Type a question or upload a photo of one. Select a timestamp in the answer to watch the explanation."
        : "Gemini is not configured on this server. You can still search for transcript passages.",
    ),
  );
  if (live()) {
    const uploadBtn = btn("Upload a photo", "primary", () =>
      $("#upload").click(),
    );
    uploadBtn.prepend(icon("paperclip"));
    intro.append(uploadBtn);
  }
  intro.append(btn("Open a YouTube link", "quiet", library));
  dialogue.append(intro);
  suggest();
}
function load(l) {
  lesson = l;
  clearVideo();
  seconds = l.boardTime || 0;
  $("#topic").textContent = l.title;
  $("#teacher").textContent = l.author || "Abdul Bari";
  const duration = l.captions.at(-1)[1];
  $("#duration").textContent = fmt(duration);
  $("#total").textContent = fmt(duration);
  $("#time").max = Math.ceil(duration);
  $("#find").value = "";
  $("#findbar").hidden = true;
  fixedTime = null;
  $("#boardSwitch").hidden = !l.image;
  if (l.image) {
    $("#frame").src = l.image;
    $("#frame").alt = l.title + " whiteboard at " + fmt(l.boardTime);
  }
  $("#mode").textContent = live() ? "Gemini" : "Transcript search";
  $("#hint").textContent = live()
    ? "Questions and attachments go to Gemini. Check the cited passages."
    : "Set GOOGLE_API_KEY on the server for answers and image analysis.";
  action("attach").hidden = !live();
  $("#boardPin").hidden = !live() || !l.image;
  q.placeholder = live()
    ? "Ask a question or paste a screenshot…"
    : "Search the lecture transcript…";
  renderCaptions();
  reset();
  if (!l.image) play();
}
const commands = {
  help,
  library,
  close,
  play,
  board: showBoard,
  transcript: () => renderCaptions(),
  zoom: () => {
    show(lesson.title + " · " + fmt(lesson.boardTime), true);
    const img = el("img", "bigFrame");
    img.src = lesson.image;
    img.alt = $("#frame").alt;
    body.append(img);
  },
  find: () => {
    $("#findbar").hidden = false;
    $("#find").focus();
  },
  closeFind: () => {
    $("#find").value = "";
    $("#findbar").hidden = true;
    renderCaptions();
  },
  reset: () => reset(),
  attach: () => $("#upload").click(),
  remove: () => {
    attached = null;
    syncAttach();
  },
  pin: editTime,
  attachBoard: () => {
    board = !board;
    attached = null;
    syncAttach();
  },
};
$$("[data-act]").forEach(
  (b) =>
    (b.onclick = () => {
      if (lesson || b.dataset.act === "close") commands[b.dataset.act]();
    }),
);
$("#frame").onclick = commands.zoom;
$("#ask").ondragover = (e) => e.preventDefault();
$("#ask").ondrop = (e) => {
  e.preventDefault();
  upload(e.dataTransfer.files[0]);
};
$("#time").oninput = (e) => setTime(Number(e.target.value));
$("#time").onchange = (e) => seek(Number(e.target.value));
$("#find").oninput = renderCaptions;
$("#find").onkeydown = (e) => {
  if (e.key === "Escape") commands.closeFind();
};
$("#ask").onsubmit = (e) => {
  e.preventDefault();
  ask(q.value);
};
$("#upload").onchange = (e) => {
  upload(e.target.files[0]);
  e.target.value = "";
};
q.oninput = () => {
  q.style.height = "auto";
  q.style.height = Math.min(q.scrollHeight, 92) + "px";
};
q.onpaste = (e) => {
  if (live() && e.clipboardData.files.length) {
    e.preventDefault();
    upload(e.clipboardData.files[0]);
  }
};
q.onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    ask(q.value);
  }
};
(async () => {
  try {
    lectures = await (await fetch("lessons.json")).json();
    const r = await fetch("/api/status", {
      signal: AbortSignal.timeout(30000),
    });
    if (!r.ok) throw Error("Could not reach the Python server");
    mode = (await r.json()).mode;
    load(
      lectures.find(
        (l) => l.id === new URLSearchParams(location.search).get("v"),
      ) || lectures[0],
    );
  } catch (err) {
    console.error(err);
    notify("The lecture files could not be loaded. Refresh to retry.");
  }
})();
