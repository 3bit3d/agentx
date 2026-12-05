// Verified self-improvement page.
const en: Record<string, string> = {
  'Tự cải tiến': 'Self-improvement',
  'Thử bản tốt hơn cho trợ lý, kỹ năng, đo bằng ca kiểm thử': 'Try better versions of agents and skills, measured on test cases',
  'Thử bản hướng dẫn tốt hơn cho trợ lý và kỹ năng, đo trên ca kiểm thử của bạn, chỉ áp dụng khi bạn đồng ý.':
    'Try better instructions for agents and skills, measured on your test cases, applied only when you agree.',
  'Chọn một trợ lý hoặc kỹ năng': 'Pick an agent or a skill',
  '1. Viết vài ca kiểm thử: yêu cầu thật và điều câu trả lời tốt phải có. 2. Chạy thí nghiệm: AgentX đo bản hiện tại, viết bản tốt hơn từ những ca trượt, rồi đo lại trên cả những ca nó chưa từng thấy. 3. Xem khác biệt và bấm Áp dụng nếu thấy ổn; hoàn tác được.':
    '1. Write a few test cases: real requests and what a good answer must have. 2. Run an experiment: AgentX measures the current version, writes a better one from the cases it failed, then measures again, including cases it never saw. 3. Review the difference and press Apply if you like it; it can be undone.',
  'Ca kiểm thử ({n})': 'Test cases ({n})',
  'Thí nghiệm': 'Experiments',
  'Chưa có': 'None yet',
  '{n} ca kiểm thử': '{n} test cases',
  'Thí nghiệm gần nhất': 'Latest experiment',

  // cases
  'Xoá ca kiểm thử này?': 'Delete this test case?',
  'AI gợi ý ca': 'Suggest cases with AI',
  'Thêm ca': 'Add case',
  'Chưa có ca kiểm thử': 'No test cases yet',
  'Mỗi ca là một yêu cầu thật bạn hay gửi, kèm vài điều câu trả lời tốt phải làm được. Cần ít nhất 3 ca; từ 6 ca trở lên, một phần được giữ kín để kiểm tra công bằng.':
    'Each case is a real request you often send, with a few things a good answer must do. At least 3 cases are needed; from 6 on, some are held out for a fair test.',
  'AI gợi ý': 'AI suggested',
  'Thêm ca kiểm thử': 'Add test case',
  'Sửa ca kiểm thử': 'Edit test case',
  'Câu trả lời tốt phải (mỗi dòng một ý)': 'A good answer must (one per line)',
  'Có tiêu đề\nDưới 150 chữ\nNhắc đúng giá sản phẩm': 'Have a title\nStay under 150 words\nQuote the right product price',
  'Ca kiểm thử AI gợi ý': 'Suggested test cases',
  'Chọn những ca đúng với cách bạn dùng. Có thể sửa sau khi thêm.': 'Pick the ones that match how you work. You can edit them afterwards.',
  'Thêm {n} ca': 'Add {n} cases',

  // experiments
  'Muốn cải thiện điều gì? (không bắt buộc)': 'What should improve? (optional)',
  'ví dụ: trả lời ngắn hơn, luôn hỏi lại khi thiếu thông tin': 'e.g. shorter answers, always ask when information is missing',
  'Chạy thí nghiệm': 'Run experiment',
  'Cần ít nhất 3 ca kiểm thử': 'At least 3 test cases are needed',
  'Khoảng {n} lượt gọi model, chạy nền. Không thay đổi gì cho tới khi bạn bấm Áp dụng.':
    'About {n} model calls, in the background. Nothing changes until you press Apply.',
  'Chưa có thí nghiệm': 'No experiments yet',
  'Mục tiêu: {g}': 'Goal: {g}',
  'Áp dụng lúc {x}': 'Applied {x}',
  'Đo bản hiện tại': 'Measuring the current version',
  'Viết bản cải tiến': 'Writing an improved version',
  'Đo bản cải tiến': 'Measuring the improved version',
  'Tốt hơn': 'Better',
  'Không rõ hơn': 'Not clearly better',
  'Kém hơn': 'Worse',
  'Đã đạt hết': 'Already passes',
  'Chưa kết luận': 'No verdict',
  'Đã áp dụng': 'Applied',
  'Đã huỷ': 'Cancelled',

  // detail
  'Áp dụng dù không rõ là tốt hơn?': 'Apply although it is not clearly better?',
  'Điểm trên các ca giữ kín không tăng rõ rệt.': 'The score on held-out cases did not rise clearly.',
  'Đã áp dụng bản cải tiến': 'Improved version applied',
  'Đã đưa về bản cũ': 'Back to the old version',
  'Vẫn hoàn tác?': 'Undo anyway?',
  'Thí nghiệm #{id}': 'Experiment #{id}',
  'Điểm trên ca giữ kín: {a} → {b}': 'Score on held-out cases: {a} → {b}',
  '(dưới 6 ca nên không có ca giữ kín; kết quả chỉ để tham khảo)': '(fewer than 6 cases, so none are held out; treat the result as a hint)',
  'Bản cũ': 'Old version',
  'Bản cải tiến': 'Improved version',
  'Ca': 'Case',
  'Nhóm': 'Set',
  'Bản mới': 'New version',
  'Giữ kín': 'Held out',
  'Luyện tập': 'Practice',
  'tụt': 'dropped',
  'Bản cũ trả lời': 'Old version answered',
  'Bản mới trả lời': 'New version answered',
  'Áp dụng': 'Apply',
  'Xoá thí nghiệm #{n}?': 'Delete experiment #{n}?',
  'Bản cải tiến vẫn được giữ, nhưng sau khi xoá sẽ không hoàn tác từ đây được nữa.': 'The improvement stays in place, but after deleting it can no longer be undone from here.',
}

export default en
