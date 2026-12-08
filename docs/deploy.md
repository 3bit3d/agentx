# Chạy AgentX trên máy chủ (VPS) bằng Docker

Cách này hợp khi bạn muốn AgentX chạy cả ngày, mở được từ điện thoại ở bất cứ đâu, và nhận webhook của Messenger,
Instagram, Threads, Lark mà không cần mở đường hầm.

## Cần có

- Một VPS Linux (2 GB RAM trở lên) đã cài Docker và Docker Compose.
- Một tên miền (hoặc tên miền con) trỏ bản ghi A về IP của VPS, ví dụ `agentx.cuahang.vn`.
- Cổng 80 và 443 mở ra Internet (để Caddy lấy chứng chỉ HTTPS).

## Cài đặt

```sh
git clone https://github.com/3bit3d/agentx.git
cd agentx
cp deploy/env.example .env
nano .env        # điền AGENTX_DOMAIN và AGENTX_SETUP_TOKEN
docker compose up -d --build
```

Tạo `AGENTX_SETUP_TOKEN` bằng `openssl rand -hex 16`. Mở `https://<tên miền>` và tạo tài khoản đầu tiên: trang
tạo tài khoản sẽ hỏi mã cài đặt này. Nhờ vậy người lạ tìm thấy máy chủ mới cũng không chiếm được AgentX của bạn.
Tài khoản tạo đầu tiên là chủ sở hữu.

Dữ liệu (cơ sở dữ liệu, bộ não, đăng nhập các CLI) nằm trong volume `agentx-data`. Sao lưu volume này là đủ.

## Cập nhật

```sh
git pull
docker compose up -d --build
```

## Đăng nhập Claude Code, Codex trên máy chủ

Cài CLI vào trong container một lần (lưu trong volume, không mất khi cập nhật):

```sh
docker compose exec agentx npm install -g @anthropic-ai/claude-code @openai/codex
```

Sau đó vào trang Mô hình AI trong AgentX và bấm Đăng nhập như trên máy tính.

## Nhiều người dùng

Có hai cách, tuỳ bạn muốn dùng chung hay tách riêng:

1. **Dùng chung một AgentX.** Chủ sở hữu vào Tài khoản, phần Người dùng, thêm tài khoản cho từng người. Mọi người
   đăng nhập bằng tài khoản của mình nhưng dùng chung bộ não, trợ lý, kênh và lịch sử. Hợp với một nhóm nhỏ cùng
   làm một việc.
2. **Mỗi người một AgentX riêng.** Trong `docker-compose.yml` bỏ dấu `#` ở khối `agentx-lan` và volume
   `agentx-lan-data`, trong `deploy/Caddyfile` bỏ dấu `#` ở khối thứ hai, rồi thêm vào `.env`:

   ```
   AGENTX_DOMAIN_LAN=lan.cuahang.vn
   AGENTX_SETUP_TOKEN_LAN=<một mã khác>
   ```

   Chạy lại `docker compose up -d --build`. Người thứ hai có AgentX riêng ở tên miền riêng, dữ liệu tách hẳn.
   Muốn thêm người nữa thì chép khối đó và đổi tên.

## Lưu ý

- Thông báo đẩy và gọi thoại cần HTTPS: Caddy lo việc này.
- Trong Chatbot và Kênh, điền "Địa chỉ công khai" là `https://<tên miền>` để Messenger, Instagram, Threads, Lark
  gọi được vào.
- Zalo cá nhân chạy được trên máy chủ, nhưng Zalo có thể nghi ngờ khi tài khoản đăng nhập từ IP ở nước ngoài.
  Nên dùng VPS đặt tại Việt Nam nếu dùng kênh này.
