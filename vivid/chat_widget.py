"""The "Ask Kuu" chat window shown on every page of the website (see kuu.py for the answers)."""

CSS = """
  .kuu-open { position: fixed; right: 16px; bottom: 16px; z-index: 50; display: flex; align-items: center; gap: 10px;
              padding: 6px 18px 6px 6px; border: 0; border-radius: 999px; cursor: pointer; font: inherit; font-weight: 700;
              color: #fff; background: #6b2bd9; box-shadow: 0 6px 22px rgba(0,0,0,.35); }
  .kuu-open img, .kuu-head img { width: 44px; height: 44px; border-radius: 50%; border: 2px solid #fff; }
  .kuu-box { position: fixed; right: 16px; bottom: 16px; z-index: 51; width: min(370px, calc(100vw - 24px));
             height: min(560px, calc(100dvh - 32px)); display: flex; flex-direction: column; overflow: hidden;
             border-radius: 18px; border: 1px solid var(--line); background: var(--bg); color: var(--fg);
             box-shadow: 0 12px 40px rgba(0,0,0,.45); }
  .kuu-open[hidden], .kuu-box[hidden], .kuu-tips[hidden] { display: none; }
  .kuu-head { display: flex; align-items: center; gap: 10px; padding: 10px 12px; background: #6b2bd9; color: #fff; }
  .kuu-head div { flex: 1; line-height: 1.25; } .kuu-head small { opacity: .9; }
  .kuu-head button { border: 0; background: none; color: #fff; font-size: 1.6rem; line-height: 1; padding: 4px 10px; cursor: pointer; }
  .kuu-log { flex: 1; overflow-y: auto; padding: 12px; font-size: .95rem; line-height: 1.45; }
  .kuu-log p { width: fit-content; max-width: 86%; margin: 0 0 8px; padding: 9px 12px; border-radius: 14px;
               white-space: pre-wrap; overflow-wrap: anywhere; }
  .kuu-log .k { background: var(--card); border: 1px solid var(--line); }
  .kuu-log .u { background: #6b2bd9; color: #fff; margin-left: auto; }
  .kuu-tips { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 12px 10px; }
  .kuu-tips button { font: inherit; font-size: .85rem; padding: 6px 11px; border-radius: 999px; cursor: pointer;
                     border: 1px solid var(--line); background: var(--card); color: var(--fg); }
  .kuu-form { display: flex; gap: 8px; padding: 10px 12px 6px; border-top: 1px solid var(--line); }
  .kuu-form input { flex: 1; min-width: 0; font: inherit; font-size: 16px; padding: 9px 13px; border-radius: 999px;
                    border: 1px solid var(--line); background: var(--card); color: var(--fg); }
  .kuu-form button { font: inherit; font-weight: 700; padding: 9px 16px; border: 0; border-radius: 999px;
                     background: #6b2bd9; color: #fff; cursor: pointer; }
  .kuu-form button:disabled { opacity: .55; cursor: default; }
  .kuu-note { margin: 0; padding: 0 14px 10px; font-size: .75rem; color: var(--muted); }
  footer { padding-bottom: 92px; }
"""

# Answers are added with textContent, never as HTML. The conversation lives only in this page.
HTML = """
<button class="kuu-open" type="button" hidden aria-haspopup="dialog"><img src="/kuu-face.jpg" alt="">Ask Kuu</button>
<section class="kuu-box" role="dialog" aria-label="Chat with Kuu" hidden>
  <div class="kuu-head"><img src="/kuu-face.jpg" alt=""><div><b>Kuu</b><br><small>AI assistant · answers questions about VIVID</small></div>
    <button type="button" aria-label="Close chat">×</button></div>
  <div class="kuu-log" aria-live="polite"><p class="k">Hello, my name is Kuu. What would you like to know about VIVID?</p></div>
  <div class="kuu-tips"><button type="button">How much is it?</button><button type="button">How do I start?</button><button type="button">How do I pay?</button><button type="button">Can I remind someone else?</button></div>
  <form class="kuu-form"><input type="text" maxlength="500" placeholder="Type your question" aria-label="Your question" autocomplete="off"><button>Send</button></form>
  <p class="kuu-note">Kuu is an AI and can make mistakes. Please don't share private details. <a href="/privacy">Privacy</a></p>
</section>
<script>
(() => {
  const $ = s => document.querySelector(s), open = $(".kuu-open"), box = $(".kuu-box"), log = $(".kuu-log"),
        tips = $(".kuu-tips"), form = $(".kuu-form"), input = form.querySelector("input"), send = form.querySelector("button");
  const history = [];
  open.hidden = false;
  const show = on => { box.hidden = !on; open.hidden = on; on ? input.focus() : open.focus(); };
  open.onclick = () => show(true);
  $(".kuu-head button").onclick = () => show(false);
  box.addEventListener("keydown", e => { if (e.key === "Escape") show(false); });
  const say = (who, text) => {
    const p = document.createElement("p"); p.className = who; p.textContent = text;
    log.append(p); log.scrollTop = log.scrollHeight; return p;
  };
  async function ask(question) {
    question = question.trim();
    if (!question || send.disabled) return;
    tips.hidden = true; input.value = ""; send.disabled = true;
    say("u", question);
    const wait = say("k", "Kuu is typing…");
    const sorry = "Sorry, I can't answer right now. Please check your connection and try again.";
    let answer = "", done = false;
    try {
      const r = await fetch("/kuu/ask", { method: "POST", headers: { "Content-Type": "application/json" },
                                          body: JSON.stringify({ question, history: history.slice(-8) }) });
      if (!r.ok) answer = (await r.json()).answer || "";
      else {
        // The answer arrives in pieces; show each one as it comes.
        const reader = r.body.getReader(), decoder = new TextDecoder();
        let rest = "";
        for (;;) {
          const { value, done: end } = await reader.read();
          if (end) break;
          const events = (rest + decoder.decode(value, { stream: true })).split("\\n\\n");
          rest = events.pop();
          for (const event of events) {
            const data = JSON.parse(event.slice(6));
            if (data.done) done = true;
            if (data.text) { answer += data.text; wait.textContent = answer; log.scrollTop = log.scrollHeight; }
          }
        }
        if (done) history.push({ role: "user", text: question }, { role: "assistant", text: answer });
        else if (answer) answer += "… (I lost the connection. Please ask me again.)";
      }
    } catch (e) { if (answer) answer += "… (I lost the connection. Please ask me again.)"; }
    wait.textContent = answer || sorry; log.scrollTop = log.scrollHeight; send.disabled = false; input.focus();
  }
  form.onsubmit = e => { e.preventDefault(); ask(input.value); };
  tips.onclick = e => { if (e.target.tagName === "BUTTON") ask(e.target.textContent); };
})();
</script>
"""
