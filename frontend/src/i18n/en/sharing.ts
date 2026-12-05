// Reminders, page watches, share links, plan meters, brain backup.
const en: Record<string, string> = {
  // reminders
  'Lời nhắc mới': 'New reminder',
  'Nhắc': 'Reminder',
  'Một lần': 'Once',
  'Sửa lời nhắc': 'Edit reminder',
  'Gửi nguyên văn lời nhắc vào hộp thông báo và Telegram, không chạy AI.': 'Sends the reminder text as it is to your notifications and Telegram, without running the AI.',
  'AI làm việc này và gửi kết quả cho bạn.': 'The AI does this and sends you the result.',
  'Chỉ nhắc tôi': 'Just remind me',
  'Giao việc cho AI': 'Give the AI a job',
  'Nhắc gì': 'Remind me to',
  'Để trống thì lấy theo nội dung': 'Leave empty to use the text',
  'Lặp lại': 'Repeat',
  'Lịch & lời nhắc': 'Schedules & reminders',

  // page watch
  'Theo dõi trang': 'Page watch',
  'Lỗi: {e}': 'Error: {e}',
  'Bỏ theo dõi trang này?': 'Stop watching this page?',
  'Mỗi {x}': 'Every {x}',
  'Mỗi {n} phút': 'Every {n} minutes',
  '15 phút': '15 minutes',
  '1 giờ': 'hour',
  '3 giờ': '3 hours',
  '12 giờ': '12 hours',
  '1 ngày': 'day',
  'Khi trang thay đổi': 'When the page changes',
  'Khi xuất hiện cụm từ': 'When a phrase appears',
  'Khi giá xuống dưới': 'When the price drops to',
  'Theo dõi trang mới': 'Watch a page',
  'Chưa theo dõi trang nào': 'No pages watched yet',
  'Ví dụ: báo khi giá sản phẩm xuống dưới 1 triệu, khi trang tuyển dụng có “Python”, hoặc khi thông báo của trường đổi.':
    'For example: tell me when a product drops below a price, when a job board mentions “Python”, or when a school notice changes.',
  'Trang': 'Page',
  'Báo khi': 'Tell me',
  'Lần kiểm tra gần nhất': 'Last check',
  'Lần báo gần nhất: {x}': 'Last alert: {x}',
  'Kiểm tra ngay': 'Check now',
  'AgentX tải trang như một trình duyệt đơn giản (không chạy JavaScript), nên trang cần đăng nhập hoặc tải nội dung bằng script sẽ không đọc được. Tin báo về hộp thông báo và Telegram. Lỗi 5 lần liền thì tự tạm dừng.':
    'AgentX loads pages like a simple browser (no JavaScript), so pages behind a login or built by scripts cannot be read. Alerts go to your notifications and Telegram. A watch pauses itself after 5 failures in a row.',
  'Sửa theo dõi': 'Edit watch',
  'Địa chỉ trang': 'Page address',
  'Để trống thì lấy tên miền': 'Leave empty to use the domain',
  'Cụm từ cần chờ': 'Phrase to wait for',
  'Mức giá': 'Price',
  'ví dụ: còn hàng': 'e.g. in stock',
  'Kiểm tra': 'Check',
  // statuses the server reports
  'Đã ghi lại lần đầu': 'First visit recorded',
  'Không đổi': 'No change',
  'Có thay đổi': 'Changed',
  'Đã thấy cụm từ': 'Phrase found',
  'Chưa thấy cụm từ': 'Phrase not found yet',
  'Không tìm thấy giá trên trang': 'No price found on the page',

  // share links
  'Chia sẻ link chỉ xem': 'Share a view-only link',
  'Link không tồn tại hoặc đã hết hạn': 'This link does not exist or has expired',
  'Người chia sẻ có thể đã thu hồi link này.': 'The person who shared it may have revoked it.',
  'Bản chụp lúc {x}': 'Snapshot taken {x}',
  'Hết hạn {x}': 'Expires {x}',
  'Chia sẻ từ AgentX · chỉ xem': 'Shared from AgentX · view only',
  'Đã hết hạn': 'Expired',
  'Không hết hạn': 'Never expires',
  '30 ngày': '30 days',
  'Đã tạo link và chép vào bộ nhớ tạm': 'Link created and copied',
  'Chia sẻ cuộc trò chuyện': 'Share conversation',
  'Chia sẻ ghi chú': 'Share note',
  'Ai có link đều xem được bản chụp cuộc trò chuyện lúc này (chỉ lời hỏi và trả lời, không có file đính kèm hay chi tiết công cụ). Tin nhắn sau này không được thêm vào.':
    'Anyone with the link can see a snapshot of this conversation as it is now (questions and answers only, no attachments or tool details). Later messages are not added.',
  'Ai có link đều xem được bản chụp ghi chú lúc này. Sửa ghi chú sau đó không làm đổi trang đã chia sẻ.':
    'Anyone with the link can see a snapshot of this note as it is now. Editing the note later does not change the shared page.',
  'Thời hạn': 'Expires after',
  'Link đang có': 'Existing links',
  'Thu hồi': 'Revoke',
  'Tạo {x}': 'Created {x}',
  '{n} lượt xem': '{n} views',
  'Tạo link khác': 'Create another link',
  'Tạo link': 'Create link',
  'Link chia sẻ': 'Share links',
  'Chưa chia sẻ gì. Bấm nút chia sẻ ở một cuộc trò chuyện hoặc một ghi chú để tạo link chỉ xem.':
    'Nothing shared yet. Use the share button on a conversation or a note to create a view-only link.',

  // plan meters
  '5 giờ': '5 hours',
  '7 ngày': '7 days',
  '{n} phút': '{n} minutes',
  'đặt lại {x}': 'resets {x}',
  'Gói: {n}%': 'Plan: {n}%',
  'Hạn mức gói đăng ký': 'Subscription limits',
  'Chưa có số liệu. Sau lượt chat đầu tiên bằng Codex hoặc Claude Code, hạn mức 5 giờ và 7 ngày của gói sẽ hiện ở đây.':
    'No data yet. After your first chat with Codex or Claude Code, the plan’s 5-hour and 7-day limits show here.',
  'Đọc từ nhật ký của CLI, không dùng mật khẩu hay token của bạn.': 'Read from the CLI’s own logs, without your password or tokens.',

  // brain backup
  'Đã sao lưu {n} bộ não': 'Backed up {n} brain(s)',
  'Khôi phục bộ não “{name}”?': 'Restore brain “{name}”?',
  'Ghi chú hiện tại được lưu một mốc trước khi khôi phục, nên vẫn lấy lại được.': 'Your current notes are saved as a checkpoint first, so this can be undone.',
  'Sao lưu bộ não lên GitHub': 'Back up brains to GitHub',
  'Kết nối GitHub ở trang Lập trình trước, rồi quay lại đây chọn kho sao lưu.': 'Connect GitHub on the Code page first, then come back here to pick a backup repository.',
  'Mỗi bộ não được đẩy lên một nhánh riêng của một kho riêng tư (private). Kho công khai bị từ chối vì bộ não chứa ký ức và ghi chú của bạn.':
    'Each brain is pushed to its own branch of a private repository. Public repositories are refused because a brain holds your memories and notes.',
  'Kho (chủ/tên-kho)': 'Repository (owner/name)',
  'Tự sao lưu mỗi ngày': 'Back up daily',
  'Lỗi thì báo vào hộp thông báo': 'Failures are reported in notifications',
  'Khôi phục…': 'Restore…',
  'Lần cuối {x} · nhánh {b}': 'Last {x} · branch {b}',
  'Chưa sao lưu · nhánh {b}': 'Not backed up yet · branch {b}',
  'Sao lưu ngay': 'Back up now',
  'Khôi phục “{name}”': 'Restore “{name}”',
  'Chưa có bản sao lưu nào trên GitHub.': 'No backups on GitHub yet.',
  'Phiên bản': 'Version',

  // open as an app
  'Mở như ứng dụng': 'Open as an app',
  'Mở trong cửa sổ riêng': 'Open in its own window',
  'Như một ứng dụng, không có tab và thanh địa chỉ': 'Like an app, without tabs or an address bar',
  'Cài vào Windows': 'Install on Windows',
  'Thêm vào Start menu và màn hình nền': 'Adds it to the Start menu and the desktop',
  'Dùng menu của trình duyệt nếu nút này không hiện hộp cài': 'Use the browser menu if this does not show an install box',
  'Đã mở AgentX trong cửa sổ riêng': 'AgentX opened in its own window',
  'Đã cài AgentX: mở từ Start menu hoặc màn hình nền': 'AgentX installed: open it from the Start menu or the desktop',
  'Trình duyệt chưa cho cài từ nút này (có thể đã cài rồi). Trong Chrome: menu ⋮ › Truyền, lưu và chia sẻ › Cài đặt trang dưới dạng ứng dụng.':
    'The browser does not offer installing from this button (it may already be installed). In Chrome: menu ⋮ › Cast, save and share › Install page as app.',
}

export default en
