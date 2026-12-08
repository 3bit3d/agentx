<div align="center">

<img src="assets/agentx-mark.svg" width="88" alt="AgentX" />

# AgentX

**Trợ lý AI của riêng bạn, chạy ngay trên máy bạn.**

Một bộ não ghi nhớ mọi thứ, những trợ lý biết làm việc, chatbot trả lời khách 24/7 và các việc tự chạy theo lịch, tất cả trong một ứng dụng.

<img src="docs/images/brain.gif" width="600" alt="Quả cầu nơ-ron: bộ não của AgentX" />

</div>

---

## Vì sao là AgentX

- **Dữ liệu là của bạn.** Bộ não là một thư mục ghi chú markdown trên máy bạn. Đổi model nào thì trí nhớ vẫn còn nguyên.
- **Dùng gói AI bạn đang có.** Chạy bằng gói Claude hoặc ChatGPT qua CLI chính chủ. Cũng dùng được API key của Anthropic, OpenAI, Gemini, OpenRouter, Groq, DeepSeek hoặc Ollama chạy trên máy.
- **Làm việc thật, không chỉ trò chuyện.** Trợ lý đọc tài liệu của bạn, gọi công cụ, kết nối dịch vụ ngoài, tự chạy theo lịch và báo kết quả cho bạn.
- **An toàn mặc định.** Mỗi công cụ có cấp quyền riêng. Lệnh rủi ro phải chờ bạn duyệt. Khoá bí mật được mã hoá.

---

## 💬 Trò chuyện biết làm việc

Hỏi bằng tiếng Việt, trợ lý tự đọc bộ não, gọi công cụ và trả lời kèm thẻ số liệu, biểu đồ và nút chọn bước tiếp theo.

<img src="docs/images/chat.gif" alt="Trợ lý đọc bộ não và trả lời kèm thẻ số liệu" />

- Khối **Tiến trình** hiện từng bước trợ lý đang làm.
- **Thẻ tương tác** ngay trong câu trả lời: ô số liệu, biểu đồ, nút chọn.
- **Gợi ý câu tiếp theo**: bấm Tab để dùng.
- Đổi model ngay trong từng lượt. Chọn mức suy nghĩ cho Claude và Codex.
- Lượt chat chạy trên máy chủ, đóng tab không mất câu trả lời.
- **Giọng nói**: nói thay vì gõ, nghe đọc to câu trả lời, gọi thoại với trợ lý và nói chen để ngắt lời.
- **Gọi trực tiếp** bằng OpenAI Realtime hoặc Gemini Live: trả lời gần như tức thì, việc thật vẫn do AgentX làm trong cuộc trò chuyện. Khoá API nằm trên máy chủ, không gửi xuống trình duyệt.
- **Tự chọn model theo câu hỏi**: câu ngắn dùng model nhanh, việc khó dùng model mạnh.
- Đính kèm ảnh và tệp. Ghim, tìm toàn văn, chia sẻ cuộc trò chuyện bằng link chỉ xem.
- Hội thoại dài tự được tóm tắt nên không vượt giới hạn của model.

<img src="docs/images/chat-dark.png" alt="Giao diện tối" />

---

## 🧠 Bộ não và trí nhớ

Mỗi bộ não là một kho ghi chú markdown, hiển thị thành **quả cầu nơ-ron 3D**. Mỗi ghi chú là một điểm sáng, bấm vào để mở ghi chú đó.

- **Trí nhớ dài hạn**: trợ lý nhớ sở thích, sự việc và quyết định của bạn. Mọi ký ức đều xem, sửa và xoá được.
- **Tự học**: sau mỗi cuộc trò chuyện, AgentX rút ra điều đáng nhớ.
- **Kỹ năng** (`SKILL.md`): dạy trợ lý một việc một lần là dùng mãi. Tải skill lên từ máy dưới dạng `.zip`.
- **Nhiều bộ não**: tách riêng công việc, cá nhân và từng khách hàng.
- **Sao lưu lên GitHub**: mỗi bộ não một nhánh trong kho riêng tư, khôi phục được phiên bản cũ.
- Xoá là xoá mềm vào thùng rác, lấy lại được.

---

## 🤖 Trợ lý và đội nhóm

<img src="docs/images/agents.png" alt="Danh sách trợ lý" />

- Mỗi **trợ lý** có vai trò, lời dặn, ảnh đại diện, model và kỹ năng riêng.
- **Ngân sách**: giới hạn token mỗi ngày và chi phí mỗi tháng. Vượt mức thì dừng và báo bạn.
- **Chấm điểm**: kết quả mỗi việc được chấm từ 1 đến 10. Điểm thấp thì chuyển cho bạn duyệt kèm nhận xét, hoặc tự làm lại một lần.
- **Bài học**: trợ lý ghi lại điều rút ra từ góp ý của bạn và dùng cho lần sau.
- **Lịch sử chạy** và trạng thái trực tiếp: đang làm, chờ duyệt, lỗi.

**Đội nhóm**: giao một việc lớn cho cả đội. Trưởng nhóm lên kế hoạch, các thành viên làm song song, rồi trưởng nhóm chấm từng bước và yêu cầu làm lại bước chưa đạt.

<img src="docs/images/teams.png" alt="Đội nhóm" />

---

## ⚙️ Tự động hoá

<img src="docs/images/tasks.png" alt="Bảng Kanban nhiệm vụ" />

- **Bảng Kanban**: giao việc rồi để AgentX tự làm trong nền. Kết quả về hộp thông báo.
- **Lịch hẹn giờ** (cron), ví dụ: "9h sáng thứ 2-4-6 viết bài Facebook", "17h thứ 6 báo cáo doanh thu".
- **Lời nhắc** một lần hoặc lặp lại, gửi qua hộp thông báo và Telegram.
- **Theo dõi trang web**: báo khi trang đổi, khi xuất hiện một cụm từ, khi giá xuống dưới mức đặt.
- **Webhook và quy trình nhiều bước** để nối với ứng dụng khác.
- **Tự cải tiến**: viết ca kiểm thử, cho AI thử bản cải tiến của trợ lý hay kỹ năng, xem khác biệt và điểm trước/sau. Chỉ áp dụng khi bạn bấm.

---

## 🛍️ Chatbot chăm sóc khách hàng

Bot trả lời khách bằng chính tài liệu trong bộ não của bạn: giờ mở cửa, bảng giá, chính sách…

<table>
<tr>
<td width="38%"><img src="docs/images/webchat.gif" alt="Khách nhắn trên website, bot trả lời" /></td>
<td><img src="docs/images/inbox.png" alt="Hộp thư khách" /></td>
</tr>
</table>

- **Kênh**: Messenger, Zalo, Telegram, Slack, Discord, Lark, Threads, và **khung chat cho website** chỉ cần một dòng `<script>`.
- **Hộp thư khách**: gom mọi kênh vào một chỗ, trả lời tay, ghi chú nội bộ. Bot có thể soạn nháp để bạn duyệt.
- **Chuyển cho người**: bot biết khi nào cần bạn. Khi bạn nhảy vào trả lời, bot nhường bạn một lúc.
- **Hồ sơ khách hàng** do bot tự viết: nhu cầu, giai đoạn, việc nên làm tiếp.
- **Quy tắc**: giờ làm việc, chủ đề cấm, từ khoá gọi nhân viên, giới hạn số tin mỗi giờ.
- Bot chạy cô lập: chỉ đọc các thư mục bạn chọn, không bao giờ thấy trí nhớ riêng của bạn.

<img src="docs/images/chatbots.png" alt="Chatbot và kênh" />

---

## 🔌 Kết nối dịch vụ ngoài (MCP)

<img src="docs/images/connections.png" alt="Kết nối MCP" />

- Kết nối **Composio, Zapier, GitHub, Notion, Asana, Cloudflare** hoặc bất kỳ máy chủ MCP nào.
- **Đăng nhập một chạm** (OAuth) hoặc dán API key. Token tự làm mới.
- Mỗi kết nối có quyền riêng: Chỉ đọc, An toàn hoặc Toàn quyền.
- Trợ lý **tự kiểm tra kết nối** trước khi làm việc, ví dụ trước khi đăng bài lên Facebook.

---

## 💻 Lập trình

<img src="docs/images/code.png" alt="Trang lập trình" />

- Mở thư mục, tạo dự án mới hoặc clone repo GitHub.
- **Trình sửa code** nhiều tab, tự lưu, tìm trong dự án.
- **Terminal thật** ngay trên trình duyệt, kể cả trên Windows.
- **Git**: xem khác biệt, commit, nhánh, pull, push, mở pull request.
- **Mốc khôi phục trước mỗi lượt AI**, với mọi model: hoàn tác rồi làm lại chỉ bằng một nút.
- **Nhánh riêng**: AI làm một việc trên thư mục riêng ở nhánh git mới (git worktree), không đụng tệp bạn đang sửa. Xong thì gộp bằng một nút.
- **Theo dõi CI của pull request**: báo khi CI đỏ hay xanh, tự sửa khi CI lỗi (tối đa 3 lần) và tự gộp khi CI xanh, nếu bạn bật.

---

## 🛡️ An toàn

Trợ lý muốn chạy lệnh trên máy? AgentX hỏi bạn trước.

<img src="docs/images/approve.gif" alt="Hộp duyệt quyền trước khi chạy lệnh" />

- **Ba chế độ** ngay dưới ô chat: Chỉ đọc, Tự động, Toàn quyền.
- **Hộp duyệt** với ba lựa chọn: Cho phép, Luôn cho phép, Từ chối. Bật "Tự duyệt mọi yêu cầu" nếu bạn muốn trợ lý chạy một mình.
- Mỗi công cụ có cấp quyền đọc, ghi hoặc nguy hiểm. Mọi lần gọi công cụ đều ghi nhật ký.
- Khoá API và token được mã hoá, luôn bị che khi hiển thị.
- **Đăng nhập hai bước** và chặn đoán mật khẩu.
- Theo dõi trang web không thể bị lừa truy cập địa chỉ nội bộ.

---

## 📊 Tổng quan và mức dùng

<table>
<tr>
<td><img src="docs/images/home.png" alt="Trang tổng quan" /></td>
<td><img src="docs/images/usage.png" alt="Mức dùng token và chi phí" /></td>
</tr>
</table>

- Token, chi phí và số lượt chạy theo ngày, theo nguồn và theo model.
- **Hạn mức gói** Claude và ChatGPT: khung 5 giờ và 7 ngày.
- Giao diện **tiếng Việt và tiếng Anh**, có chế độ sáng và tối.

<img src="docs/images/models.png" alt="Chọn model AI" />

---

## 🚀 Bắt đầu

Cần **Python 3.11+** và **Node.js 20+**.

Trên Windows, bấm đúp `start.bat`. Lần đầu chạy, nó cài mọi thứ và tạo biểu tượng **AgentX** trên màn hình nền. Từ đó chỉ cần bấm biểu tượng: AgentX mở trong cửa sổ riêng, máy chủ chạy nền để lịch và lời nhắc vẫn hoạt động khi bạn đóng cửa sổ. Biểu tượng AgentX ở khay hệ thống (cạnh đồng hồ) cho biết AgentX đang chạy. Bấm vào để mở, bấm chuột phải để khởi động lại hoặc tắt hẳn.

Sau đó vào **Mô hình AI** và chọn model:

- **Claude Code**: cài `claude` rồi đăng nhập.
- **ChatGPT (Codex)**: cài `codex` rồi chạy `codex login`.
- Hoặc dán API key của nhà cung cấp bạn dùng, hay dùng Ollama trên máy.

Muốn AgentX chạy cả ngày trên máy chủ, có HTTPS và nhiều người dùng: xem [Chạy trên máy chủ bằng Docker](docs/deploy.md).

Từ dòng lệnh: `agentx ask "câu hỏi"`, `agentx task "việc cần làm"`, `agentx status` (chạy `agentx.cmd` trên Windows).

<details>
<summary>Chạy tay, phát triển và kiểm thử</summary>

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r backend\requirements.txt
cd frontend; npm install; npm run build; cd ..
cd backend; ..\.venv\Scripts\python -m agentx
```

Mở http://127.0.0.1:8787. Khi phát triển giao diện, chạy thêm `npm run dev` trong `frontend/`.

Cấu hình qua biến môi trường tiền tố `AGENTX_` hoặc file `.env`, ví dụ `AGENTX_PORT=9000`.

Kiểm thử:

```powershell
cd backend; ..\.venv\Scripts\python -m pytest -q
```

Cấu trúc:

```
backend/agentx/   FastAPI + SQLite: engines (Claude Code, Codex, API), công cụ, dịch vụ, kênh, máy chủ MCP nội bộ
frontend/src/     React 19 + MUI + TanStack Query
brains/           bộ não của bạn (markdown), không nằm trong mã nguồn
data/             database, khoá bí mật, nhật ký, không nằm trong mã nguồn
```

</details>

---

## 👤 Tác giả

**Minh Vũ**

Nếu AgentX hữu ích với bạn, bạn có thể ủng hộ tác giả:

| Ngân hàng | Số tài khoản | Chủ tài khoản |
|---|---|---|
| Techcombank | `1111111993` | Vũ Đức Minh |

---

<div align="center">
<sub>Ảnh trong README chụp từ bản demo với dữ liệu mẫu của một quán cà phê giả định.</sub>
</div>
