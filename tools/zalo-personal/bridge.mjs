// Bridge between AgentX and a personal Zalo account through zca-js (an UNOFFICIAL API: Zalo may lock an account
// that uses it). AgentX talks to this process with one JSON object per line.
//
//   node bridge.mjs login    QR login. Prints {"event":"qr","image":<base64 png>}, then "scanned", "expired",
//                            "declined", and finally {"event":"ok","session":{...},"uid","name"} or "error".
//   node bridge.mjs listen   First stdin line: the saved session. Prints "connected", "message", "friend_request"
//                            events and "closed". Later stdin lines are commands, each answered by
//                            {"event":"sent","id",...} or {"event":"failed","id","message"}:
//                              {"id","cmd":"send","thread","group","text"}  -> msgId
//                              {"id","cmd":"find","phone"}                  -> user {uid,name,avatar}
//                              {"id","cmd":"accept","uid"}                  -> accept a friend request
//
// The session (cookies) never touches the disk here: AgentX keeps it encrypted in its database.
import readline from "node:readline";
import { FriendEventType, LoginQRCallbackEventType, ThreadType, Zalo } from "zca-js";

const out = (obj) => process.stdout.write(JSON.stringify(obj) + "\n");
const fail = (message) => { out({ event: "error", message: String(message?.message || message) }); process.exit(1); };
process.on("unhandledRejection", fail);
const zalo = new Zalo({ selfListen: true, checkUpdate: false, logging: false });

async function profile(api) {
  const uid = String(api.getOwnId() || "");
  let name = "";
  try {
    const info = await api.fetchAccountInfo();
    const p = info?.profile || info || {};
    name = p.displayName || p.zaloName || "";
  } catch { /* the name is only shown on the card */ }
  return { uid, name };
}

async function login() {
  let session = null;
  const api = await zalo.loginQR({ language: "vi" }, (ev) => {
    switch (ev.type) {
      case LoginQRCallbackEventType.QRCodeGenerated: out({ event: "qr", image: ev.data.image }); break;
      case LoginQRCallbackEventType.QRCodeScanned: out({ event: "scanned", name: ev.data?.display_name || "" }); break;
      case LoginQRCallbackEventType.QRCodeExpired: out({ event: "expired" }); ev.actions?.abort(); break;
      case LoginQRCallbackEventType.QRCodeDeclined: out({ event: "declined" }); ev.actions?.abort(); break;
      case LoginQRCallbackEventType.GotLoginInfo: session = ev.data; break;
    }
  });
  if (!session) fail("Zalo không trả thông tin đăng nhập");
  out({ event: "ok", session, ...(await profile(api)) });
  process.exit(0);
}

function text(content) {
  if (typeof content === "string") return content;
  const c = content || {};
  return [c.title, c.description, c.href].filter((x) => typeof x === "string" && x).join("\n");
}

async function listen() {
  const lines = readline.createInterface({ input: process.stdin });
  const it = lines[Symbol.asyncIterator]();
  const first = await it.next();
  if (first.done) fail("thiếu phiên đăng nhập");
  const api = await zalo.login(JSON.parse(first.value));
  const me = await profile(api);
  out({ event: "ready", ...me });
  api.listener.on("connected", () => out({ event: "connected" }));
  api.listener.on("closed", (code, reason) => { out({ event: "closed", code, reason: String(reason || "") }); process.exit(2); });
  api.listener.on("error", (e) => out({ event: "warning", message: String(e?.message || e) }));
  api.listener.on("message", (m) => {
    const d = m.data || {};
    out({
      event: "message", group: m.type === ThreadType.Group, thread: String(m.threadId), self: !!m.isSelf,
      from: String(d.uidFrom || ""), name: d.dName || "", msgId: String(d.msgId || ""), msgType: d.msgType || "",
      text: d.msgType === "chat.voice" ? "" : text(d.content), attachment: typeof d.content !== "string",
      voice: d.msgType === "chat.voice" ? String(d.content?.href || "") : "",
      mentions: (d.mentions || []).map((x) => String(x.uid)),
    });
  });
  api.listener.on("friend_event", (ev) => {
    if (ev.type !== FriendEventType.REQUEST || ev.isSelf) return;
    out({ event: "friend_request", uid: String(ev.data?.fromUid || ""), message: String(ev.data?.message || "") });
  });
  api.listener.start({ retryOnClose: true });
  for await (const line of { [Symbol.asyncIterator]: () => it }) {
    let cmd;
    try { cmd = JSON.parse(line); } catch { continue; }
    try {
      if (cmd.cmd === "send") {
        const res = await api.sendMessage({ msg: cmd.text }, String(cmd.thread), cmd.group ? ThreadType.Group : ThreadType.User);
        out({ event: "sent", id: cmd.id, msgId: String(res?.message?.msgId ?? "") });
      } else if (cmd.cmd === "find") {
        const u = await api.findUser(String(cmd.phone));
        out({ event: "sent", id: cmd.id, user: { uid: String(u?.uid || ""), name: u?.display_name || u?.zalo_name || "", avatar: u?.avatar || "" } });
      } else if (cmd.cmd === "accept") {
        await api.acceptFriendRequest(String(cmd.uid));
        out({ event: "sent", id: cmd.id });
      } else {
        out({ event: "failed", id: cmd.id, message: "lệnh không hỗ trợ: " + cmd.cmd });
      }
    } catch (e) {
      out({ event: "failed", id: cmd.id, message: String(e?.message || e) });
    }
  }
  process.exit(0); // AgentX closed stdin: the channel was switched off
}

const mode = process.argv[2];
if (mode === "login") await login();
else if (mode === "listen") await listen();
else fail("dùng: node bridge.mjs login | listen");
