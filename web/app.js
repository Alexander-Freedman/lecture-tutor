// page behavior. server calls live in api.js
// 1 helpers  2 citations  3 pager  4 quiz  5 flashcards  6 chat  7 start

const $ = (id) => document.getElementById(id);
const messages = $("messages");

const DEFAULT_SUGGESTIONS = ["Explain the main idea of this lecture", "Quiz me", "Make flashcards"];

let courses = [];
let course = null;          // selected course
let busy = false;           // waiting for a reply
const savedChats = {};      // course_id -> messages, kept across switches

// ---------- 1 helpers ----------

// h(tag, attrs, ...children) builds an element; falsy children are skipped
function h(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.filter((c) => c != null && c !== false && c !== 0 && c !== ""));
  return node;
}

// escape the reply, then allow **bold**, *italic*, `code` and lists
function formatText(text) {
  const escaped = text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const inline = (s) =>
    s.replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
  return escaped
    .split(/\n{2,}/)
    .map((block) => {
      const lines = block.split("\n");
      const list = (tag, marker) =>
        `<${tag}>${lines.map((l) => `<li>${inline(l.replace(marker, ""))}</li>`).join("")}</${tag}>`;
      if (lines.every((l) => /^\s*[-*] /.test(l))) return list("ul", /^\s*[-*] /);
      if (lines.every((l) => /^\s*\d+[.)] /.test(l))) return list("ol", /^\s*\d+[.)] /);
      return `<p>${inline(block).replace(/\n/g, "<br>")}</p>`;
    })
    .join("");
}

const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// re-adds a class so its animation plays again
function replay(node, className) {
  node.classList.remove(className);
  void node.offsetWidth;
  node.classList.add(className);
}

function scrollToBottom() {
  messages.scrollTop = messages.scrollHeight;
}

// ---------- 2 citations + source panel ----------

function citationLinks(citations, label = "Sources:") {
  return h("div", { class: "citations" },
    label && h("span", { class: "citations__label" }, label),
    ...citations.map((c) => {
      const isVideo = c.start_sec != null;
      const title = isVideo ? `Jump to ${formatTime(c.start_sec)} in the video` : `Open page ${c.page}`;
      return h("button", { class: "cite", type: "button", title, onclick: () => openSource(c) }, c.label);
    })
  );
}

function formatTime(sec) {
  const hours = Math.floor(sec / 3600);
  const min = Math.floor((sec % 3600) / 60);
  const s = String(sec % 60).padStart(2, "0");
  return hours ? `${hours}:${String(min).padStart(2, "0")}:${s}` : `${min}:${s}`;
}

// open the video at that second or the pdf at that page
function openSource(c) {
  const url = c.url.split("#")[0]; // the server may already add #t=; we add our own
  const youtube = url.match(/(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/)([\w-]{11})/)?.[1];
  const sec = c.start_sec;
  let view, openUrl;

  if (youtube) {
    view = h("iframe", {
      class: "is-video", title: c.label, allowfullscreen: true,
      allow: "autoplay; encrypted-media; picture-in-picture",
      src: `https://www.youtube-nocookie.com/embed/${youtube}?start=${sec || 0}&autoplay=1`,
    });
    openUrl = `https://www.youtube.com/watch?v=${youtube}&t=${sec || 0}s`;
  } else if (sec != null) {
    openUrl = `${url}#t=${sec}`; // #t= starts at that second
    view = h("video", { src: openUrl, controls: true, autoplay: true });
  } else {
    openUrl = c.page ? `${url}#page=${c.page}` : url;
    // other sites block embedding their pdfs, so only embed our own
    const ours = new URL(c.url, location.href).origin === location.origin;
    view = ours
      ? h("iframe", { class: "is-pdf", title: c.label, src: openUrl })
      : h("p", { class: "source__note" },
          `This PDF opens on the course website. Use the link below to see ${c.page ? `page ${c.page}` : "it"}.`);
  }

  $("source-title").textContent = c.label;
  $("source-body").replaceChildren(view);
  $("source-open").href = openUrl;
  $("source-panel").hidden = false;
  $("source-panel").scrollIntoView({ behavior: "smooth", block: "nearest" }); // on phones the panel is below the chat
}

function closeSource() {
  $("source-panel").hidden = true;
  $("source-body").replaceChildren(); // stops the video too
}

// ---------- 3 pager ----------

// previous / count / next bar shared by quizzes and flashcards
function makePager(onPrev, onNext) {
  const prev = h("button", { class: "btn btn--secondary", type: "button", onclick: onPrev }, "Previous");
  const next = h("button", { class: "btn btn--secondary", type: "button", onclick: onNext }, "Next");
  const count = h("span", { class: "flashcard-nav__count" });
  return {
    el: h("div", { class: "flashcard-nav" }, prev, count, next),
    next,
    update(index, total, text) {
      count.textContent = text;
      prev.disabled = index === 0;
      next.disabled = index === total - 1;
    },
  };
}

// ---------- 4 quiz ----------

function quizCard(quiz, citations) {
  const total = quiz.questions.length;
  const solved = [];    // answered right
  const firstTry = [];  // first answer right?
  let current = 0;

  const summary = h("p", { class: "quiz-summary" });
  const pager = makePager(() => show(current - 1), () => show(current + 1));
  const boxes = quiz.questions.map((q, i) => questionBox(q, i));

  function show(i) {
    current = i;
    boxes.forEach((box, j) => (box.hidden = j !== i));
    const done = solved.filter(Boolean).length;
    pager.update(i, total, `Question ${i + 1} of ${total}` + (done ? ` · ${done} correct` : ""));
    // after a right answer, next becomes the main button
    const moveOn = solved[i] && i < total - 1;
    pager.next.className = moveOn ? "btn" : "btn btn--secondary";
    pager.next.textContent = moveOn ? "Next question" : "Next";
  }

  function questionBox(q, i) {
    const name = `${quiz.quiz_id}-${q.id}-${Math.random().toString(36).slice(2, 7)}`;
    const answerArea =
      q.type === "mcq"
        ? q.choices.map((choice) =>
            h("label", { class: "choice" }, h("input", { type: "radio", name, value: choice }), h("span", {}, choice)))
        : [h("input", { type: "text", placeholder: "Type your answer", "aria-label": `Answer to question ${i + 1}` })];
    const getAnswer = () =>
      q.type === "mcq" ? box.querySelector("input:checked")?.value || "" : box.querySelector("input").value.trim();

    const checkBtn = h("button", { class: "btn", type: "button", onclick: check }, "Check");
    const error = h("span", { class: "field-error" });
    const feedback = h("div");
    const cite = citations[q.citation_index];
    const box = h("div", { class: "question", oninput: () => (error.textContent = "") },
      h("p", { class: "question__prompt" }, q.prompt),
      ...answerArea,
      h("div", { class: "question__actions" }, checkBtn, cite && citationLinks([cite], "Review:"), error),
      feedback
    );

    async function check() {
      const answer = getAnswer();
      if (!answer) {
        error.textContent = q.type === "mcq" ? "Pick an answer first." : "Type an answer first.";
        return;
      }
      checkBtn.disabled = true;
      checkBtn.textContent = "Checking…";
      try {
        const result = await api.checkAnswer(quiz.quiz_id, q.id, answer);
        feedback.className = `feedback ${result.correct ? "feedback--good" : "feedback--bad"}`;
        feedback.replaceChildren(h("strong", {}, result.correct ? "Correct." : "Incorrect."), result.feedback);
        if (result.citations?.length) feedback.append(citationLinks(result.citations, "Review:"));
        checkBtn.textContent = result.correct ? "Nice work!" : "Try again";
        checkBtn.disabled = result.correct;
        firstTry[i] ??= result.correct;

        box.classList.remove("is-wrong");
        if (result.correct) {
          solved[i] = true;
          box.classList.add("is-correct");
          box.querySelectorAll("input").forEach((input) => (input.disabled = true));
          celebrate();
          if (solved.filter(Boolean).length === total) {
            summary.textContent = `All done! You got ${firstTry.filter(Boolean).length} of ${total} right on the first try.`;
          }
        } else {
          replay(box, "is-wrong"); // red glow + shake each wrong try
        }
        show(i);
      } catch (err) {
        feedback.className = "feedback feedback--bad";
        feedback.textContent = `Couldn't check that answer (${err.message}).`;
        checkBtn.textContent = "Check";
        checkBtn.disabled = false;
      }
    }
    return box;
  }

  const card = h("div", { class: "card" },
    h("p", { class: "card__title" }, `Quiz: ${total} question${total > 1 ? "s" : ""}`),
    h("div", { class: "card__body" }, ...boxes, total > 1 && pager.el, summary)
  );
  show(0);
  return card;
}

// confetti for ~2.5s; skipped with reduced motion, hidden tabs, or one already falling
let confettiFalling = false;
function celebrate() {
  if (reducedMotion() || document.hidden || confettiFalling) return;
  confettiFalling = true;

  const canvas = h("canvas", { class: "confetti" });
  const ctx = canvas.getContext("2d");
  const scale = Math.min(devicePixelRatio || 1, 1.5);
  canvas.width = innerWidth * scale;
  canvas.height = innerHeight * scale;
  ctx.scale(scale, scale);
  document.body.append(canvas);

  const colors = ["#0b874b", "#3fb878", "#8fd6ad", "#2b7bba", "#f2c14e", "#ffffff"];
  const rand = (min, max) => min + Math.random() * (max - min);
  const pieces = Array.from({ length: 100 }, () => ({
    x: rand(0, innerWidth), y: rand(-20 - innerHeight * 0.5, -20),
    w: rand(6, 12), h: rand(8, 16),
    vx: rand(-1.5, 1.5), vy: rand(2, 5),
    angle: rand(0, Math.PI), spin: rand(-0.2, 0.2),
    color: colors[Math.floor(Math.random() * colors.length)],
  }));

  const duration = 2600;
  const start = performance.now();
  requestAnimationFrame(function frame(now) {
    const t = now - start;
    ctx.clearRect(0, 0, innerWidth, innerHeight);
    ctx.globalAlpha = Math.min(1, Math.max(0, (duration - t) / 600)); // fade out
    for (const p of pieces) {
      p.x += p.vx + Math.sin((t + p.y) / 300) * 0.6; // flutter
      p.y += p.vy;
      p.vy += 0.03; // gravity
      p.angle += p.spin;
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.angle);
      ctx.fillStyle = p.color;
      ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h * Math.abs(Math.cos(p.angle)));
      ctx.restore();
    }
    if (t < duration && !document.hidden) requestAnimationFrame(frame);
    else {
      canvas.remove();
      confettiFalling = false;
    }
  });
}

// ---------- 5 flashcards ----------

function flashcardDeck(cards, citations) {
  let index = 0;
  let flipped = false;

  const side = h("span", { class: "flashcard__side" });
  const text = h("span", { class: "flashcard__text" });
  const face = h("button", { class: "flashcard", type: "button" }, side, text);
  const source = h("div");
  const pager = makePager(() => go(-1), () => go(1));

  function show() {
    const card = cards[index];
    face.classList.toggle("is-flipped", flipped);
    side.textContent = flipped ? "Back" : "Front";
    text.textContent = flipped ? card.back : card.front;
    pager.update(index, cards.length, `Card ${index + 1} of ${cards.length}`);
    const cite = citations[card.citation_index];
    source.replaceChildren(...(cite ? [citationLinks([cite], "Source:")] : []));
  }
  function flip() {
    flipped = !flipped;
    show();
  }
  // step +1 next, -1 previous
  function go(step) {
    face.style.transform = "";
    if (index + step < 0 || index + step >= cards.length) return; // out of range: snap back
    index += step;
    flipped = false;
    show();
    face.classList.remove("slide-from-left", "slide-from-right");
    replay(face, step > 0 ? "slide-from-right" : "slide-from-left");
  }

  // swipe left = next, right = previous, tap = flip
  let startX = null;
  let dx = 0;
  face.addEventListener("pointerdown", (e) => {
    startX = e.clientX;
    dx = 0;
    face.setPointerCapture(e.pointerId);
    face.classList.add("is-dragging");
  });
  face.addEventListener("pointermove", (e) => {
    if (startX === null) return;
    dx = e.clientX - startX;
    face.style.transform = `translateX(${dx}px) rotate(${dx / 40}deg)`;
  });
  function endDrag() {
    if (startX === null) return;
    startX = null;
    face.classList.remove("is-dragging");
    if (dx < -70) go(1);
    else if (dx > 70) go(-1);
    else {
      face.style.transform = "";
      if (Math.abs(dx) < 6) flip();
    }
  }
  face.addEventListener("pointerup", endDrag);
  face.addEventListener("pointercancel", () => { dx = 0; endDrag(); });
  // arrows change cards; enter/space flip (detail 0 = keyboard click)
  face.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") go(1);
    if (e.key === "ArrowLeft") go(-1);
  });
  face.addEventListener("click", (e) => { if (e.detail === 0) flip(); });

  show();
  return h("div", { class: "card" },
    h("p", { class: "card__title" }, `Flashcards: ${cards.length}`),
    h("div", { class: "card__body" },
      face,
      h("p", { class: "flashcard__hint" }, "Tap to flip. Swipe left or right to change cards."),
      source,
      pager.el
    )
  );
}

// ---------- 6 chat ----------

function addMessage(node) {
  messages.append(node);
  scrollToBottom();
  return node;
}

function addStudentMessage(text) {
  addMessage(h("div", { class: "msg msg--student" }, h("div", { class: "msg__bubble" }, text)));
}

function addErrorMessage(text) {
  addMessage(h("div", { class: "msg msg--error" }, h("div", { class: "msg__bubble" }, text)));
}

function addTutorMessage(reply, { rateable = true } = {}) {
  const text = h("div", { class: "msg__text" });
  text.innerHTML = formatText(reply.reply || "");
  const citations = reply.citations || [];
  addMessage(h("div", { class: "msg msg--tutor" },
    text,
    citations.length && citationLinks(citations),
    reply.quiz && quizCard(reply.quiz, citations),
    reply.flashcards?.length && flashcardDeck(reply.flashcards, citations),
    reply.memory_updated?.length && memoryNote(reply.memory_updated),
    rateable && thumbs(reply.message_id || `m_${Date.now()}`)
  ));
}

// "memory updated" line; click it to see what the tutor saved
function memoryNote(items) {
  return h("details", { class: "memory-note" },
    h("summary", {}, "Memory updated"),
    h("ul", {}, ...items.map((item) => h("li", {}, item)))
  );
}

// thumbs up/down under each reply; click again to clear
const THUMB_PATH = "M7 11v9H4v-9zm0 0 4-7a2 2 0 0 1 2 2v3h5.5a2 2 0 0 1 2 2.3l-1.2 7A2 2 0 0 1 17.3 20H7";
function thumbIcon(flip) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  if (flip) svg.style.transform = "rotate(180deg)";
  svg.innerHTML = `<path d="${THUMB_PATH}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>`;
  return svg;
}
function thumbs(messageId) {
  const thanks = h("span", { class: "rate__thanks" });
  const buttons = [["up", "Helpful"], ["down", "Not helpful"]].map(([rating, label]) => {
    const button = h("button", {
      class: "rate__btn", type: "button", "aria-label": label, title: label, "aria-pressed": "false",
      onclick: async () => {
        const on = button.getAttribute("aria-pressed") !== "true";
        buttons.forEach((b) => b.setAttribute("aria-pressed", "false"));
        button.setAttribute("aria-pressed", String(on));
        thanks.textContent = on ? "Thanks for the feedback" : "";
        try {
          await api.sendFeedback(course.course_id, messageId, on ? rating : null);
        } catch {
          thanks.textContent = "Couldn't save that feedback";
        }
      },
    }, thumbIcon(rating === "down"));
    return button;
  });
  return h("div", { class: "rate" }, ...buttons, thanks);
}

function showSuggestions(list = DEFAULT_SUGGESTIONS) {
  $("suggestions").replaceChildren(
    ...list.map((s) => h("button", { class: "suggestion", type: "button", onclick: () => send(s) }, s))
  );
}

async function send(text) {
  const message = text.trim();
  if (!message || busy || !course) return;
  busy = true;
  $("send-btn").disabled = true;
  $("chat-input").value = "";
  autoGrow();
  $("suggestions").replaceChildren();

  addStudentMessage(message);
  const thinking = addMessage(h("div", { class: "msg msg--tutor" }, h("div", { class: "msg__text typing" }, "Thinking…")));
  try {
    const reply = await api.sendChat(course.course_id, message);
    thinking.remove();
    addTutorMessage(reply);
    if (reply.open) openSource(reply.open); // the tutor asked to show the video
    showSuggestions(reply.suggestions?.length ? reply.suggestions : DEFAULT_SUGGESTIONS);
  } catch (err) {
    thinking.remove();
    addErrorMessage(`Something went wrong talking to the tutor (${err.message}). Try again.`);
  } finally {
    busy = false;
    $("send-btn").disabled = false;
    $("chat-input").focus();
  }
}

// ---------- 7 start ----------

function greet() {
  const hour = new Date().getHours();
  const hello = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  addTutorMessage({
    reply: `${hello}! I'm your study partner for **${course.title}**. Ask me anything about the lectures, or ask for a quiz or flashcards. Every answer links to the exact moment in the lecture.`,
  }, { rateable: false });
  showSuggestions();
}

async function selectCourse(courseId) {
  if (course) savedChats[course.course_id] = [...messages.childNodes]; // keep this course's chat
  course = courses.find((c) => c.course_id === courseId);
  $("crumb-course").textContent = course.title;
  messages.replaceChildren();
  closeSource();
  if (savedChats[courseId]) {
    messages.append(...savedChats[courseId]);
    $("suggestions").replaceChildren();
  } else {
    await showEarlierChats(courseId);
    if (course.course_id !== courseId) return; // switched course while loading
    greet();
  }
  scrollToBottom();
}

// a returning student's earlier turns in this course, from the server (plain text, no cards)
async function showEarlierChats(courseId) {
  let turns = [];
  try {
    turns = await api.getHistory(courseId);
  } catch {
    return; // the chat still works without its history
  }
  if (course.course_id !== courseId || !turns.length) return;
  addMessage(h("p", { class: "chat__divider" }, "Earlier chats"));
  for (const t of turns) {
    addStudentMessage(t.message);
    addTutorMessage({ reply: t.reply }, { rateable: false });
  }
  addMessage(h("p", { class: "chat__divider" }, "Today"));
}

// clears the chat on screen only (memory lives on the server)
function resetChat() {
  if (!course || busy) return;
  delete savedChats[course.course_id];
  messages.replaceChildren();
  closeSource();
  greet();
  $("chat-input").focus();
}

// grow the input with its text, up to 140px
function autoGrow() {
  const input = $("chat-input");
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 140)}px`;
}

$("course-select").addEventListener("change", (e) => selectCourse(e.target.value));
$("reset-btn").addEventListener("click", resetChat);
$("source-close").addEventListener("click", closeSource);
$("chat-input").addEventListener("input", autoGrow);
$("chat-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { // enter sends, shift+enter = new line
    e.preventDefault();
    send(e.target.value);
  }
});
$("chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  send($("chat-input").value);
});

async function start() {
  $("student-id").textContent = api.STUDENT_ID;
  $("mode-note").textContent = api.isFake ? "(demo with fake data)" : "";
  $("switch-student").hidden = api.isFake; // the picker only exists on the tutor server

  // avatar photo if assets/avatar.png exists, else initials
  const avatar = $("avatar");
  avatar.textContent = api.STUDENT_ID.slice(0, 2).toUpperCase();
  const photo = new Image();
  photo.onload = () => {
    avatar.style.backgroundImage = `url(${photo.src})`;
    avatar.textContent = "";
  };
  photo.src = "assets/avatar.png";

  try {
    courses = await api.getCourses();
  } catch (err) {
    return addErrorMessage(`Couldn't load your courses (${err.message}).`);
  }
  if (!courses.length) return addErrorMessage("You're not enrolled in any courses with a tutor yet.");
  $("course-select").append(...courses.map((c) => h("option", { value: c.course_id }, c.title)));
  await selectCourse(courses[0].course_id);
}

start();
