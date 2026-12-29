// Two small helpers. The website itself decides everything again: who is signed in, and what a form may hold.
const warning = document.querySelector(".soon");

// A page that comes back with the "Back" button is loaded again, so the website can refuse it.
addEventListener("pageshow", (event) => { if (event.persisted) location.reload(); });

// The warning before the sign-out. The website is asked for the time left, so other windows count too.
async function look() {
  let next = 15;
  try {
    const answer = await fetch("/time-left");
    const { seconds } = await answer.json();
    if (seconds <= 0) return location.replace("/signed-out?quiet=yes");
    const soon = Number(warning.dataset.warn);
    warning.hidden = seconds > soon;
    next = Math.min(15, seconds > soon ? seconds - soon : seconds) + 0.2;
  } catch { /* the portal is closed for a moment */ }
  setTimeout(look, next * 1000);
}
if (warning) {
  warning.querySelector("button").addEventListener("click", async () => {
    await fetch("/stay", { method: "POST" });
    warning.hidden = true;
  });
  look();
}

// What is typed in a form is kept for the next sign-in. It is not sent.
const form = document.querySelector("form[data-keep]");
if (form) {
  let waiting;
  let left = false;
  form.addEventListener("submit", () => { left = true; clearTimeout(waiting); });
  form.addEventListener("input", () => {
    clearTimeout(waiting);
    waiting = setTimeout(() => { if (!left) fetch(form.dataset.keep, { method: "POST", body: new URLSearchParams(new FormData(form)) }); }, 400);
  });
}

// While a paper is read, the same. The page says what came of it.
const reading = document.querySelector("[data-working-at]");
if (reading) {
  const again = setInterval(async () => {
    try {
      const answer = await fetch(reading.dataset.workingAt);
      if ((await answer.json()).done) { clearInterval(again); location.reload(); }
    } catch { /* the portal is closed for a moment */ }
  }, 2000);
}

// While the assistant works, the page looks every two seconds if the answer is there. This is not activity, so the sign-out still comes.
const working = document.querySelector("[data-working]");
if (working) {
  const again = setInterval(async () => {
    try {
      const answer = await fetch(`/ask/done/${working.dataset.working}`);
      if ((await answer.json()).done) { clearInterval(again); location.replace("/ask"); }
    } catch { /* the portal is closed for a moment */ }
  }, 2000);
}
