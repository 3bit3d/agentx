// Zalo (personal, Bot, OA), WhatsApp, WeChat and the internal API channel: names, setup steps, fields.
const en: Record<string, string> = {
  // personal Zalo
  'Zalo cá nhân': 'Personal Zalo',
  'Đây là cách KHÔNG chính thức: Zalo có thể khoá tài khoản dùng nó. Nên dùng một nick Zalo bán hàng riêng, đừng dùng nick chính.':
    'This is NOT an official method: Zalo may lock an account that uses it. Use a separate Zalo account for sales, not your main one.',
  'Bấm Quét mã QR, rồi mở Zalo trên điện thoại › biểu tượng QR › quét và xác nhận đăng nhập.':
    'Click Scan QR code, then open Zalo on your phone › the QR icon › scan and confirm the login.',
  'Tin bạn tự nhắn từ điện thoại vẫn hiện trong Hộp thư, và bot tạm nhường cuộc đó cho bạn.':
    'Messages you type on your phone still show in the inbox, and the bot steps aside in that chat for a while.',
  'Zalo chỉ cho một phiên Zalo Web mỗi tài khoản: mở Zalo Web ở nơi khác thì AgentX tạm ngừng 30 phút rồi mới nối lại.':
    'Zalo allows one Zalo Web session per account: if you open Zalo Web elsewhere, AgentX pauses for 30 minutes before reconnecting.',
  'Cần Node.js trên máy chạy AgentX. Lần đầu AgentX tự cài thư viện zca-js (mã nguồn mở) từ npm.':
    'Node.js must be installed on the computer running AgentX. The first time, AgentX installs the open-source zca-js library from npm.',
  'Phiên đăng nhập': 'Login session',
  'Tạo bằng cách quét mã QR, không nhập tay': 'Created by scanning the QR code, not typed in',
  'Trả lời ở đâu': 'Where to answer',
  'Chỉ tin nhắn riêng': 'Private messages only',
  'Riêng và nhóm khi được tag': 'Private, and groups when tagged',
  'Zalo cá nhân dùng cách không chính thức: Zalo có thể khoá tài khoản. Nên dùng một nick bán hàng riêng.':
    'Personal Zalo uses an unofficial method: Zalo may lock the account. Use a separate sales account.',
  'Đăng nhập lại bằng mã QR': 'Log in again with a QR code',
  'Quét mã QR': 'Scan QR code',
  'Đăng nhập Zalo cá nhân': 'Personal Zalo login',
  'Mã QR đăng nhập Zalo': 'Zalo login QR code',
  'Lấy mã mới': 'Get a new code',
  'Đang mở Zalo…': 'Opening Zalo…',
  'Lần đầu: đang cài thư viện Zalo (khoảng nửa phút)…': 'First time: installing the Zalo library (about half a minute)…',
  'Mở Zalo trên điện thoại › biểu tượng mã QR › quét mã này.': 'Open Zalo on your phone › the QR code icon › scan this code.',
  'Đã quét. Bấm Đăng nhập trên điện thoại để xác nhận.': 'Scanned. Tap Log in on your phone to confirm.',
  'Mã QR đã hết hạn.': 'The QR code has expired.',
  'Bạn đã từ chối đăng nhập trên điện thoại.': 'You declined the login on your phone.',
  'Đã huỷ.': 'Cancelled.',

  // Zalo Bot
  'Zalo Bot': 'Zalo Bot',
  'Mở Zalo, tìm "Zalo Bot Manager" (hoặc vào bot.zaloplatforms.com) và tạo một bot mới. Tên bot phải bắt đầu bằng "Bot".':
    'Open Zalo, find "Zalo Bot Manager" (or go to bot.zaloplatforms.com) and create a new bot. Its name must start with "Bot".',
  'Chép Bot token Zalo gửi cho bạn và dán vào đây.': 'Copy the Bot token Zalo sends you and paste it here.',
  'Khách tìm bot trong Zalo và nhắn riêng cho bot. Không cần địa chỉ công khai: AgentX tự hỏi Zalo tin mới.':
    'Customers find the bot in Zalo and message it privately. No public address is needed: AgentX asks Zalo for new messages.',
  'Trong nhóm (nếu gói bot cho vào nhóm), bot chỉ trả lời khi được gọi đúng tên.':
    'In groups (if the bot plan allows groups), the bot answers only when called by its name.',
  'Zalo không cho sửa hay xoá tin đã gửi, và mỗi tin tối đa 2000 ký tự; câu trả lời dài được chia thành nhiều tin.':
    'Zalo does not allow editing or deleting sent messages, and a message holds at most 2000 characters; long answers are split.',
  'Bot token': 'Bot token',
  'Zalo Bot Manager › bot của bạn › Token. Dạng 1234567890:AbC…': 'Zalo Bot Manager › your bot › Token. Looks like 1234567890:AbC…',

  // Zalo OA
  'Zalo OA': 'Zalo OA',
  'Vào developers.zalo.me, tạo ứng dụng và liên kết với Official Account của bạn.':
    'Go to developers.zalo.me, create an app and link it to your Official Account.',
  'Xác thực tên miền: chọn cách tải file HTML, dán tên file hoặc mã vào ô "Mã xác thực tên miền", lưu kênh rồi bấm Xác thực bên Zalo.':
    'Domain verification: choose the HTML file method, paste the file name or code into "Domain verification code", save the channel, then click Verify on Zalo.',
  'Lấy Refresh token trong Công cụ › API Explorer, dán cùng App ID, App secret key và OA secret key.':
    'Get a Refresh token in Tools › API Explorer and paste it with the App ID, App secret key and OA secret key.',
  'Webhook: dán địa chỉ AgentX hiện sau khi lưu, bật sự kiện user_send_text, user_send_image, user_send_file và oa_send_text.':
    'Webhook: paste the address AgentX shows after saving, and turn on the user_send_text, user_send_image, user_send_file and oa_send_text events.',
  'Zalo chỉ cho OA trả lời trong một khoảng thời gian sau tin cuối của khách; quá hạn AgentX giữ tin lại và báo bạn.':
    'Zalo lets an OA reply only for a while after the customer’s last message; after that AgentX holds the reply and tells you.',
  'App ID': 'App ID',
  'developers.zalo.me › ứng dụng của bạn › Thông tin': 'developers.zalo.me › your app › Information',
  'App secret key': 'App secret key',
  'OA secret key': 'OA secret key',
  'Ứng dụng › Webhook › OA Secret Key (dùng để kiểm tra tin đến đúng là từ Zalo)':
    'App › Webhook › OA Secret Key (used to check incoming messages really come from Zalo)',
  'Refresh token': 'Refresh token',
  'Ứng dụng › Công cụ › API Explorer: chọn OA, lấy Access token và Refresh token':
    'App › Tools › API Explorer: pick the OA and get an Access token and a Refresh token',
  'Mã xác thực tên miền': 'Domain verification code',
  'Dán tên file zalo_verifier….html, thẻ meta hoặc mã Zalo đưa khi xác thực tên miền':
    'Paste the zalo_verifier….html file name, the meta tag or the code Zalo gives for domain verification',

  // WhatsApp
  'WhatsApp': 'WhatsApp',
  'Vào developers.facebook.com, tạo ứng dụng loại Doanh nghiệp và thêm sản phẩm WhatsApp, gắn số điện thoại doanh nghiệp.':
    'Go to developers.facebook.com, create a Business app, add the WhatsApp product and attach your business phone number.',
  'Dán Phone number ID, Access token (nên là token vĩnh viễn của System User) và App secret.':
    'Paste the Phone number ID, the Access token (preferably a permanent System User token) and the App secret.',
  'WhatsApp › Configuration › Webhook: dán Callback URL và Verify token AgentX hiện sau khi lưu, đăng ký trường messages.':
    'WhatsApp › Configuration › Webhook: paste the Callback URL and Verify token AgentX shows after saving, and subscribe to the messages field.',
  'WhatsApp chỉ cho trả lời tự do trong 24 giờ kể từ tin cuối của khách; quá hạn AgentX giữ lại và báo bạn.':
    'WhatsApp allows free replies only within 24 hours of the customer’s last message; after that AgentX holds the reply and tells you.',
  'Phone number ID': 'Phone number ID',
  'Meta app › WhatsApp › API Setup › Phone number ID': 'Meta app › WhatsApp › API Setup › Phone number ID',
  'Access token': 'Access token',
  'Nên dùng token vĩnh viễn của System User (Business Settings › System users)':
    'Preferably a permanent System User token (Business Settings › System users)',
  'App secret': 'App secret',

  // WeChat
  'WeChat': 'WeChat',
  'Cần một WeChat Official Account đã xác minh (hoặc tài khoản thử nghiệm) và địa chỉ HTTPS công khai của AgentX.':
    'You need a verified WeChat Official Account (or the test account) and a public HTTPS address for AgentX.',
  'Ở mp.weixin.qq.com › Cấu hình cơ bản: thêm IP máy AgentX vào IP whitelist.':
    'On mp.weixin.qq.com › Basic configuration: add the IP of the AgentX computer to the IP whitelist.',
  'Dán AppID, AppSecret (và EncodingAESKey nếu dùng Chế độ an toàn) rồi lưu.':
    'Paste the AppID, the AppSecret (and the EncodingAESKey if you use Safe mode), then save.',
  'Cấu hình máy chủ: dán URL và Token AgentX hiện sau khi lưu (Token là Verify token), chọn chế độ mã hoá, rồi bật.':
    'Server configuration: paste the URL and Token AgentX shows after saving (the Token is the Verify token), pick the encryption mode, then enable it.',
  'WeChat chỉ cho trả lời trong 48 giờ kể từ tin cuối của khách, và mỗi tin khoảng 600 chữ.':
    'WeChat allows replies only within 48 hours of the customer’s last message, about 600 characters per message.',
  'AppID': 'AppID',
  'mp.weixin.qq.com › Cài đặt và phát triển › Cấu hình cơ bản (bắt đầu bằng wx)':
    'mp.weixin.qq.com › Settings and development › Basic configuration (starts with wx)',
  'AppSecret': 'AppSecret',
  'Cùng trang với AppID': 'On the same page as the AppID',
  'EncodingAESKey': 'EncodingAESKey',
  'Chỉ cần khi chọn Chế độ an toàn (Safe mode) trong cấu hình máy chủ': 'Only needed when you choose Safe mode in the server configuration',

  // internal API
  'API nội bộ': 'Internal API',
  'Tạo kênh và gắn một chatbot. AgentX hiện một địa chỉ bí mật: ai có địa chỉ đó đều hỏi được chatbot, nên chỉ để ở máy chủ của bạn.':
    'Create the channel and attach a chatbot. AgentX shows a secret address: anyone with it can ask the chatbot, so keep it on your own server.',
  'Gửi POST tới địa chỉ đó với JSON {"user_id": "nv-01", "text": "câu hỏi", "user_name": "An"}.':
    'Send a POST to that address with JSON {"user_id": "staff-01", "text": "question", "user_name": "An"}.',
  'AgentX trả {"reply": "…"} khi chatbot trả lời xong (chờ tối đa 2 phút). Nếu chưa xong hoặc đang chờ người duyệt, reply là null; câu trả lời vẫn nằm trong Hộp thư khách.':
    'AgentX returns {"reply": "…"} once the chatbot has answered (waiting up to 2 minutes). If it is not done or waits for approval, reply is null; the answer still lands in the customer inbox.',
  'Mỗi user_id là một cuộc trò chuyện riêng, giữ được ngữ cảnh. Tối đa 30 câu hỏi mỗi phút cho mỗi kênh.':
    'Each user_id is its own conversation and keeps its context. At most 30 questions per minute per channel.',
}

export default en
