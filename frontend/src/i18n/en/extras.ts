// Auto mode, group chat, undoing learning rounds, plan accounts, plugins, push notifications, users, ElevenLabs.
const en: Record<string, string> = {
  // auto mode
  '{name} bắt đầu tự tìm việc': '{name} started looking for work',
  'Đang làm…': 'Working…',
  'Tự làm việc': 'Works on its own',
  'mỗi ngày': 'every day',
  'mỗi {n} giờ': 'every {n} hours',
  'lần trước {time}': 'last {time}',
  'lần tới {time}': 'next {time}',
  'Tập trung: {focus}': 'Focus: {focus}',
  'Chế độ tự làm việc': 'Auto mode',
  'Cứ vài giờ trợ lý tự xem bộ não và bảng việc, chọn một việc hữu ích trong vai trò của mình để làm hoặc đưa lên bảng việc, rồi báo vào hộp thông báo. Trợ lý không nhắn cho ai, không xoá, không tiêu tiền.':
    'Every few hours the agent looks at the brain and the task board, picks one useful job in its own role, does it or puts it on the board, then reports to your notifications. It never messages anyone, deletes anything or spends money.',
  'Bật tự làm việc': 'Turn on auto mode',
  'Bao lâu một lần': 'How often',
  'Mỗi tuần': 'Every week',
  'Mỗi ngày': 'Every day',
  'Hai ngày một lần': 'Every two days',
  'Mỗi {n} giờ': 'Every {n} hours',
  'Tập trung vào (không bắt buộc)': 'Focus on (optional)',
  'Ví dụ: theo dõi giá đối thủ, cập nhật wiki sản phẩm': 'For example: track competitor prices, keep the product wiki up to date',

  // group chat
  'Nhóm chat nhiều trợ lý': 'Group chat with several agents',
  'Chọn từ 2 đến 8 trợ lý. Mỗi tin bạn gửi, các trợ lý trả lời lần lượt và thấy câu trả lời của nhau. Gõ @tên để chỉ gọi một trợ lý.':
    'Pick 2 to 8 agents. For each message you send, they answer in turn and see each other\'s answers. Type @name to call just one agent.',
  'Cần ít nhất hai trợ lý. Tạo thêm trợ lý ở trang Trợ lý.': 'You need at least two agents. Create more on the Agents page.',
  'Bắt đầu nhóm chat': 'Start the group chat',
  'Nhóm {n} trợ lý': 'Group of {n} agents',
  'Nhóm chat nhiều trợ lý…': 'Group chat with several agents…',
  'Các trợ lý trả lời lần lượt, gọi nhau bằng @tên': 'Agents answer in turn and call each other with @name',
  'Nhắn cho cả nhóm, gõ @tên để gọi riêng một trợ lý…': 'Message the whole group, type @name to call one agent…',

  // learning rounds
  'Hoàn tác lượt học này?': 'Undo this learning round?',
  'Các tệp nó đã đổi sẽ trở về như trước lượt học: {files}': 'The files it changed go back to how they were before: {files}',
  'Tệp đã bị sửa sau lượt học': 'A file was edited after this round',
  'Đã hoàn tác lượt học': 'Learning round undone',
  'Các lượt tự học': 'Learning rounds',
  'Mỗi lần AgentX tự học (ký ức, bài học của trợ lý) là một lượt. Hoàn tác là trả các tệp về như trước lượt đó.':
    'Each time AgentX learns on its own (memories, agent lessons) is one round. Undoing it puts the files back as they were before that round.',
  'Chưa có lượt tự học nào.': 'No learning rounds yet.',

  // plan accounts
  'Gỡ tài khoản {name}?': 'Remove account {name}?',
  'AgentX xoá thư mục đăng nhập của tài khoản này trên máy. Tài khoản gói của bạn không bị ảnh hưởng.':
    'AgentX deletes this account\'s login folder on this machine. Your plan account itself is not affected.',
  'Hết hạn mức, nghỉ tới {time}': 'Limit reached, resting until {time}',
  'Chưa đăng nhập': 'Not signed in',
  'Đã đăng nhập · {plan}': 'Signed in · {plan}',
  'Đã đăng nhập': 'Signed in',
  'Tài khoản gói của {name}': '{name} plan accounts',
  'Thêm tài khoản gói khác. Khi tài khoản đang dùng hết hạn mức, AgentX tự chạy lại lượt đó bằng tài khoản kế tiếp và để tài khoản kia nghỉ tới lúc được làm mới.':
    'Add more plan accounts. When the one in use reaches its limit, AgentX reruns that turn on the next account and lets the first one rest until it resets.',
  'Tài khoản chính': 'Main account',
  'Gỡ': 'Remove',
  'Tên tài khoản, ví dụ: Gói công ty': 'Account name, for example: Company plan',
  'Thêm tài khoản': 'Add account',
  'Khi đăng nhập tài khoản phụ, hãy chọn đúng tài khoản Claude khác trên trang đăng nhập (đăng xuất claude.ai trong trình duyệt trước nếu cần).':
    'When signing in an extra account, pick the other Claude account on the sign-in page (sign out of claude.ai in the browser first if needed).',
  'Tài khoản gói': 'Plan accounts',

  // plugins
  'Bật plugin {name}?': 'Turn on plugin {name}?',
  'Plugin là mã Python chạy trên máy này với quyền của AgentX. Chỉ bật khi bạn đã đọc tệp hoặc tin người viết: {file}':
    'A plugin is Python code that runs on this machine with AgentX\'s rights. Only turn it on if you have read the file or trust its author: {file}',
  'Plugin Python': 'Python plugins',
  'Quét lại': 'Rescan',
  'Thả một tệp .py vào thư mục dưới đây là thêm công cụ cho mọi model. Xem README.md trong thư mục để biết cách viết.':
    'Drop a .py file in the folder below to add tools for every model. See README.md in that folder for how to write one.',
  'Chưa có plugin nào trong thư mục.': 'No plugins in the folder yet.',
  'Công cụ: {list}': 'Tools: {list}',
  'Đọc lại tệp rồi bật lại': 'Read the file again, then turn it back on',
  'Plugin: {name}': 'Plugin: {name}',

  // push notifications
  'Trình duyệt chưa cho phép thông báo. Mở cài đặt trang web để cho phép.': 'The browser has not allowed notifications. Allow them in the site settings.',
  'Đã bật thông báo trên thiết bị này': 'Notifications are on for this device',
  'Đã gửi thông báo thử': 'Test notification sent',
  'Thông báo đẩy chỉ chạy khi mở AgentX qua https hoặc localhost.': 'Push notifications only work when AgentX is opened over https or on localhost.',
  'Trình duyệt này không hỗ trợ thông báo đẩy. Trên iPhone, hãy thêm AgentX vào Màn hình chính rồi mở từ đó.':
    'This browser does not support push notifications. On iPhone, add AgentX to the Home Screen and open it from there.',
  'Thông báo đẩy': 'Push notifications',
  'Nhận thông báo trên máy tính, điện thoại kể cả khi không mở AgentX': 'Get notifications on your computer or phone even when AgentX is not open',
  'Đã bật ở đây': 'On here',
  'Bật lại trên thiết bị này': 'Turn on again for this device',
  'Bật trên thiết bị này': 'Turn on for this device',
  'Gửi thử': 'Send a test',

  // users
  'Đã thêm người dùng': 'User added',
  'Xoá tài khoản {name}?': 'Delete the account of {name}?',
  'Người này bị đăng xuất ngay và không vào được AgentX nữa. Dữ liệu chung vẫn giữ nguyên.':
    'They are signed out at once and can no longer open AgentX. Shared data stays as it is.',
  'Người dùng': 'Users',
  'Mọi người có tài khoản dùng chung bộ não, trợ lý và kênh của AgentX này. Cần không gian riêng cho từng người thì chạy mỗi người một AgentX (xem hướng dẫn cài lên máy chủ).':
    'Everyone with an account shares the brains, agents and channels of this AgentX. For a private workspace per person, run one AgentX each (see the server setup guide).',
  'bạn': 'you',
  'Xác thực 2 bước': 'Two-step login',
  'Thêm người dùng': 'Add a user',
  'Mật khẩu (ít nhất 8 ký tự)': 'Password (at least 8 characters)',
  'Chỉ chủ sở hữu mới thêm hoặc xoá người dùng.': 'Only the owner can add or remove users.',
  'Mã cài đặt': 'Setup code',
  'Giá trị AGENTX_SETUP_TOKEN bạn đặt khi chạy AgentX trên máy chủ': 'The AGENTX_SETUP_TOKEN value you set when starting AgentX on the server',

  // ElevenLabs
  'Đã lưu khoá ElevenLabs, tìm thấy {n} giọng': 'ElevenLabs key saved, {n} voices found',
  'Edge miễn phí, có giọng Việt. OpenAI và ElevenLabs cần khoá API; lỗi thì tự chuyển sang Edge.':
    'Edge is free and has Vietnamese voices. OpenAI and ElevenLabs need an API key; on errors AgentX falls back to Edge.',
  'Đã có khoá · {n} giọng, gồm cả giọng bạn tự tạo hay nhân bản trên ElevenLabs.':
    'Key saved · {n} voices, including the ones you designed or cloned on ElevenLabs.',
  'Giọng rất tự nhiên, đọc được tiếng Việt. Tạo khoá API ở elevenlabs.io › Developers › API Keys, cho quyền Text to Speech và Voices (đọc).':
    'Very natural voices that can read Vietnamese. Create an API key at elevenlabs.io › Developers › API Keys with Text to Speech and Voices (read) access.',
  'không có tiếng Việt': 'no Vietnamese',
  'Xoá khoá': 'Remove key',
  'Khoá API': 'API key',

  // auto model routing
  'Tự chọn model theo câu hỏi': 'Pick the model per question',
  'Câu ngắn, chào hỏi dùng model nhanh; việc khó như phân tích, lập kế hoạch, viết code dùng model mạnh; còn lại dùng model chính. Cuộc trò chuyện hay trợ lý đã chọn model riêng thì giữ nguyên.':
    'Short messages and greetings go to the quick model; hard work such as analysis, planning and code goes to the strong model; the rest uses the main model. A chat or agent with its own model keeps it.',
  'Bật tự chọn model': 'Turn on model routing',
  'Dùng model chính': 'Use the main model',
  'Model nhanh': 'Quick model',
  'Model mạnh': 'Strong model',
  'Chào hỏi, câu ngắn, tra cứu một dòng. Nên chọn model rẻ và nhanh.': 'Greetings, short messages, one-line lookups. Pick a cheap, fast model.',
  'Phân tích, kế hoạch, viết code, câu hỏi dài, cuộc trò chuyện gắn dự án code.': 'Analysis, planning, writing code, long questions, chats tied to a code project.',
  'Thử một câu': 'Try a message',
  'Nhanh': 'Quick',
  'Chính': 'Main',
  'Mạnh': 'Strong',
  'nhanh': 'quick',
  'chính': 'main',
  'mạnh': 'strong',
  '{model} (tự chọn: {tier})': '{model} (routed: {tier})',

  // live voice calls
  'Kiểu cuộc gọi thoại': 'Voice call type',
  'Gọi trực tiếp dùng model nói chuyện thời gian thực: trả lời gần như tức thì, ngắt lời tự nhiên, việc thật thì nhờ AgentX làm. Cần khoá API OpenAI hoặc Gemini, tính tiền theo phút nói.':
    'Live calls use a realtime speech model: it answers almost at once, you can talk over it, and it hands real work to AgentX. Needs an OpenAI or Gemini API key, billed per minute of audio.',
  'Từng lượt (model chat)': 'Turn by turn (chat model)',
  'Gọi trực tiếp': 'Live call',
  'Không mở được micro. Cho phép trình duyệt dùng micro rồi thử lại.': 'Could not open the microphone. Allow the browser to use it and try again.',
  'Phiên đăng nhập đã hết, hãy đăng nhập lại': 'Your session expired, please sign in again',
  'Mất kết nối tới AgentX': 'Lost the connection to AgentX',
  'Cuộc gọi bị lỗi': 'The call failed',
  'Cuộc gọi đã kết thúc': 'The call has ended',
  'Đang nhờ AgentX làm…': 'Asking AgentX…',
  'AgentX đang làm: {req}': 'AgentX is working on: {req}',
  'Kết thúc': 'Hang up',

  // CI watch
  'Theo dõi CI': 'CI watch',
  'Theo dõi PR': 'Watch a PR',
  'AgentX xem CI của pull request vài phút một lần, báo khi đỏ hay xanh, có thể tự sửa và tự gộp.':
    'AgentX checks a pull request\'s CI every few minutes, tells you when it turns red or green, and can fix and merge it.',
  'Thôi theo dõi': 'Stop watching',
  'Đang xử lý…': 'Working…',
  'đã sửa {n}/{max} lần': 'fixed {n}/{max} times',
  'Tự sửa': 'Auto-fix',
  'Tự gộp': 'Auto-merge',
  'Xem lần sửa': 'See the fix',
  'Theo dõi CI của pull request': 'Watch a pull request\'s CI',
  'Pull request đang mở': 'Open pull request',
  'Không có pull request nào đang mở': 'No open pull requests',
  'Tự sửa khi CI lỗi': 'Fix it when CI fails',
  'AI đọc log lỗi, sửa trên một thư mục riêng của nhánh PR, commit rồi AgentX đẩy lên. Tối đa 3 lần cho mỗi PR.':
    'The AI reads the failing logs, fixes them in a separate folder on the PR branch and commits, then AgentX pushes. At most 3 times per PR.',
  'Tự gộp khi CI xanh': 'Merge it when CI passes',
  'Chỉ gộp khi mọi kiểm tra đều qua, PR không phải bản nháp và không xung đột. Quy tắc bảo vệ nhánh trên GitHub vẫn được giữ.':
    'Merges only when every check passes, the PR is not a draft and has no conflicts. GitHub branch protection rules still apply.',
  'Cách gộp': 'Merge method',
  'Theo dõi': 'Watch',
  'CI xanh': 'CI passed',
  'CI lỗi': 'CI failed',
  'CI đang chạy': 'CI running',
  'Không có CI': 'No CI',
  'Chưa kiểm tra': 'Not checked yet',

  // separate branches
  'Xoá nhánh riêng?': 'Delete the separate branch?',
  '“{name}”: thư mục của nó bị xoá; nhánh git và các commit vẫn còn trong dự án gốc.':
    '“{name}”: its folder is deleted; the git branch and its commits stay in the main project.',
  'Xoá nhánh riêng': 'Delete separate branch',
  '{msg}. Xoá luôn thì các thay đổi đó mất hẳn, không hoàn tác được.': '{msg}. Deleting now loses those changes for good; this cannot be undone.',
  'Xoá cả thay đổi?': 'Delete the changes too?',
  'Đã xoá nhánh riêng': 'Separate branch deleted',
  'nhánh riêng': 'separate branch',
  'Đã tạo nhánh riêng {name}': 'Created separate branch {name}',
  'Gộp vào dự án gốc?': 'Merge into the main project?',
  'Gộp nhánh {branch} vào dự án gốc. Thay đổi chưa commit ở nhánh riêng được commit trước; dự án gốc được lưu mốc nên hoàn tác được.':
    'Merges {branch} into the main project. Uncommitted changes on the branch are committed first; the main project gets a checkpoint so this can be undone.',
  'Đã gộp {branch} vào {into}': 'Merged {branch} into {into}',
  'Gộp vào dự án gốc': 'Merge into main project',
  'Ngay trong thư mục này': 'Right in this folder',
  'AI sửa thẳng các tệp bạn đang mở': 'The AI edits the files you have open',
  'Trên nhánh riêng mới': 'On a new separate branch',
  'Một thư mục riêng trên nhánh git mới, gộp lại khi xong': 'Its own folder on a new git branch, merged back when done',
  'Nhánh riêng mới': 'New separate branch',
  'AgentX tạo một thư mục mới trên nhánh git riêng, từ commit hiện tại. AI làm ở đó, không đụng tới tệp bạn đang sửa. Xong việc thì gộp vào dự án gốc.':
    'AgentX makes a new folder on its own git branch from the current commit. The AI works there without touching the files you are editing. Merge it into the main project when done.',
  'Tên việc (không bắt buộc)': 'Job name (optional)',
  'ví dụ: sửa trang đăng nhập': 'for example: fix the login page',
  'Tạo và mở chat': 'Create and open chat',
  'Trước khi gộp {x}': 'Before merging {x}',
  'Bỏ lượt lỡ': 'Missed run skipped',
}

export default en
