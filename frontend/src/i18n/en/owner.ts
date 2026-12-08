// You on your own chat apps, quiet hours, agent and team files, inbox numbers.
const en: Record<string, string> = {
  // your chats on Zalo, Slack, WhatsApp
  'Đã gửi tin thử tới {n} nơi': 'Test message sent to {n} places',
  'Gửi thông báo thử': 'Send a test notification',
  'Chat của bạn trên Zalo, Slack, WhatsApp…': 'Your chats on Zalo, Slack, WhatsApp…',
  'Nhắn từ các chat này là ra lệnh cho AgentX, chatbot không chen vào. Thông báo cũng gửi về đây.':
    'Messages from these chats are commands to AgentX; the chatbot stays out. Notifications are sent here too.',
  'Mở hộp thư': 'Open the inbox',
  'Nhắn một tin cho kênh của bạn (ví dụ tài khoản Zalo đang nối với AgentX) từ tài khoản cá nhân, rồi mở cuộc trò chuyện đó trong Hộp thư khách và bấm "Đây là tôi".':
    'From your personal account, send a message to one of your channels (for example the Zalo account connected to AgentX), then open that conversation in the customer inbox and click "This is me".',
  'kênh đang tắt': 'channel is off',
  'Nhận thông báo ở chat này': 'Get notifications in this chat',
  'Bỏ đánh dấu': 'Unmark',
  'Gõ /new trong chat để bắt đầu cuộc trò chuyện mới.': 'Type /new in the chat to start a new conversation.',
  'Bỏ đánh dấu là tôi': 'Unmark as me',
  'Đây là tôi': 'This is me',
  'Nhắn từ chat này là ra lệnh cho AgentX': 'Messages from this chat are commands to AgentX',
  'Đây là chat của bạn: tin nhắn ở đây đi thẳng tới AgentX như trợ lý riêng, chatbot không trả lời. Thông báo cũng gửi về đây.':
    'This is your own chat: messages here go straight to AgentX as your personal assistant, and the chatbot does not answer. Notifications are sent here too.',

  // quiet hours
  'Giờ yên lặng': 'Quiet hours',
  'Giữ thông báo lại, hết giờ gửi một bản tóm tắt': 'Hold notifications and send one summary when the quiet hours end',
  'Đang yên lặng': 'Quiet now',
  'Bật giờ yên lặng': 'Turn on quiet hours',
  'Múi giờ': 'Time zone',
  'Máy này đang ở {tz}': 'This computer is on {tz}',
  'Lời nhắc bạn tự đặt vẫn gửi ngay': 'Reminders you set yourself still come through at once',
  'Đang giữ {n} thông báo, sẽ gửi tóm tắt khi hết giờ yên lặng.': 'Holding {n} notifications; a summary is sent when the quiet hours end.',

  // agents and teams as a file
  'Tệp không phải bản xuất trợ lý của AgentX': 'This file is not an AgentX agent export',
  'Đã nhập {a} trợ lý, {t} đội': 'Imported {a} agents, {t} teams',
  'Thiếu kỹ năng: {list}': 'Missing skills: {list}',
  'Xuất': 'Export',
  'Nhập': 'Import',
  'Nhập trợ lý và đội': 'Import agents and teams',
  '{n} trợ lý': '{n} agents',
  '{n} đội': '{n} teams',
  'Kèm {n} kỹ năng': 'Includes {n} skills',
  'Khi trùng tên với cái đã có': 'When the name is already taken',
  'Thêm thành bản sao (an toàn)': 'Add as a copy (safe)',
  'Thay bằng bản trong tệp': 'Replace with the one in the file',
  'Prompt, cài đặt và bài học của trợ lý trùng tên sẽ bị thay bằng bản trong tệp.':
    'The prompt, settings and lessons of agents with the same name will be replaced by the ones in the file.',

  // inbox numbers
  'Thống kê': 'Statistics',
  'Thống kê hộp thư': 'Inbox statistics',
  '{n} giây': '{n} s',
  '{n} giờ': '{n} h',
  'Tin khách gửi': 'Customer messages',
  'Bot tự xử lý': 'Handled by the bot',
  '{n} cuộc không cần bạn': '{n} chats without you',
  'Thời gian trả lời': 'Response time',
  '{n}% trong 5 phút': '{n}% within 5 minutes',
  'Đang chờ trả lời': 'Waiting for a reply',
  'Bot {a} · Bạn {b}': 'Bot {a} · You {b}',
  'Theo kênh': 'By channel',
  'Chưa có tin nhắn nào trong khoảng này.': 'No messages in this period.',
  'Cuộc': 'Chats',
  'Tin khách': 'Customer msgs',
  'Bạn trả lời': 'Your replies',
  'Trả lời sau': 'Answered after',
  'Trung vị: một nửa số lần khách được trả lời nhanh hơn mức này': 'Median: half of the answers came faster than this',
  'Thời gian trả lời tính từ tin đầu tiên khách gửi tới lúc bot hoặc bạn trả lời. "Bot tự xử lý" là cuộc khách có nhắn mà không cần bạn trả lời hay chuyển cho nhân viên. Không tính chat của chính bạn.':
    'Response time runs from the first message a customer sends until the bot or you reply. "Handled by the bot" counts chats where the customer wrote and neither you replied nor the chat was handed to staff. Your own chats are not counted.',
}

export default en
