// all server calls (readme contract 2).
// API_BASE null = fake-endpoint.json. the tutor server rewrites this line to its own address when it serves the page.

const API_BASE = null;

// the student picked on the server's /students page (a cookie); s123 when there is none, e.g. with fake replies
const STUDENT_ID = decodeURIComponent(document.cookie.match(/(?:^|; )tutor_student=([^;]*)/)?.[1] || "") || "s123";

const api = {
  STUDENT_ID,
  isFake: !API_BASE,

  // get /courses -> [{ course_id, title }]
  async getCourses() {
    if (API_BASE) return request("GET", `/courses?student_id=${encodeURIComponent(STUDENT_ID)}`);
    return (await fake()).courses;
  },

  // post /chat -> { reply, citations, quiz, flashcards, suggestions? }
  async sendChat(courseId, message) {
    if (API_BASE) return request("POST", "/chat", { student_id: STUDENT_ID, course_id: courseId, message });
    const options = (await fake()).chat[courseId] || [];
    await pause(350);
    const text = message.toLowerCase();
    const match =
      options.find((o) => o.match.some((word) => text.includes(word))) || // keyword match
      options.find((o) => o.match.length === 0);                          // else default reply
    return structuredClone(match.response); // copy so repeated quizzes don't share state
  },

  // get /history -> [{ course_id, message, reply, at }], this student's earlier turns in a course
  async getHistory(courseId) {
    if (API_BASE) {
      return request("GET", `/history?student_id=${encodeURIComponent(STUDENT_ID)}&course_id=${encodeURIComponent(courseId)}`);
    }
    return [];
  },

  // post /check_answer -> { correct, feedback, citations }
  async checkAnswer(quizId, questionId, answer) {
    if (API_BASE) {
      return request("POST", "/check_answer", { student_id: STUDENT_ID, quiz_id: quizId, question_id: questionId, answer });
    }
    const key = (await fake()).answer_key[quizId]?.[questionId];
    await pause(200);
    if (!key) return { correct: false, feedback: "(Fake endpoint has no answer for this question.)", citations: [] };
    const given = answer.trim().toLowerCase();
    const correct = key.accept.some((a) => given.includes(a.toLowerCase()));
    return { correct, feedback: correct ? key.right : key.wrong, citations: [] };
  },

  // post /feedback { message_id, rating: "up" | "down" | null }; not in the contract yet
  async sendFeedback(courseId, messageId, rating) {
    if (API_BASE) return request("POST", "/feedback", { student_id: STUDENT_ID, course_id: courseId, message_id: messageId, rating });
    return { ok: true };
  },
};

async function request(method, path, body) {
  const res = await fetch(API_BASE + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `server error ${res.status}`);
  return res.json();
}

// fake-endpoint.json, loaded once
let fakeData = null;
async function fake() {
  fakeData ??= await (await fetch("fake-endpoint.json")).json();
  return fakeData;
}

// fake network delay; skipped in background tabs (timers get throttled)
function pause(ms) {
  return document.hidden ? Promise.resolve() : new Promise((resolve) => setTimeout(resolve, ms));
}
