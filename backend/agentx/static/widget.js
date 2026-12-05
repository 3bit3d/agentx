/* AgentX chat bubble. Embed with:
   <script src="https://your-agentx/api/public/widget.js" data-key="KEY" data-color="#4680FF" async></script> */
(function () {
  var s = document.currentScript || document.querySelector('script[data-key][src*="widget.js"]');
  if (!s || window.__agentxChat) return;
  window.__agentxChat = true;
  var key = s.getAttribute("data-key"), color = s.getAttribute("data-color") || "#4680FF";
  var origin = new URL(s.src).origin, open = false;
  var btn = document.createElement("button");
  btn.setAttribute("aria-label", "Chat");
  btn.style.cssText = "position:fixed;right:20px;bottom:20px;width:56px;height:56px;border-radius:50%;border:0;cursor:pointer;" +
    "background:" + color + ";color:#fff;box-shadow:0 6px 20px rgba(0,0,0,.2);z-index:2147483646;display:flex;align-items:center;justify-content:center";
  btn.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>';
  var frame = document.createElement("iframe");
  frame.title = "Chat";
  frame.style.cssText = "position:fixed;right:20px;bottom:88px;width:370px;max-width:calc(100vw - 24px);height:560px;max-height:calc(100vh - 110px);" +
    "border:0;border-radius:16px;box-shadow:0 12px 40px rgba(0,0,0,.22);z-index:2147483647;display:none;background:#fff";
  btn.onclick = function () {
    open = !open;
    if (open && !frame.src) frame.src = origin + "/api/public/web/" + encodeURIComponent(key);
    frame.style.display = open ? "block" : "none";
  };
  document.body.appendChild(frame);
  document.body.appendChild(btn);
})();
