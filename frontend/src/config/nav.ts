// One source of truth for the sidebar and the Ctrl+K command palette.
// Every page lives in exactly one group, nothing is hidden, and names
// say what the page does (no "Partners" for agents or "Cookies" for logins).
import {
  Book1, Box1, Brodcast, Calendar1, ChartSquare, Code1, Cpu, Data, DocumentCode, Element3, Folder2, Hierarchy, Link21, MessageText1,
  Profile2User, Setting2, User, Lamp, People, Messages2, MessageQuestion, Personalcard, TrendUp,
} from 'iconsax-react'
import type { ComponentType } from 'react'

export interface NavItem { id: string; label: string; path: string; icon: ComponentType<{ size?: number | string; variant?: 'Linear' | 'Bulk' | 'Bold' | 'Outline' | 'TwoTone' | 'Broken'; color?: string }>; hint: string }
export interface NavGroup { label: string; items: NavItem[] }

export const NAV: NavGroup[] = [
  {
    label: '',
    items: [
      { id: 'dashboard', label: 'Tổng quan', path: '/', icon: Element3, hint: 'Số liệu, việc gần đây, mức dùng' },
      { id: 'chat', label: 'Trò chuyện', path: '/chat', icon: MessageText1, hint: 'Chat với AgentX, lịch sử, tìm kiếm' },
    ],
  },
  {
    label: 'Khách hàng',
    items: [
      { id: 'inbox', label: 'Hộp thư khách', path: '/inbox', icon: Messages2, hint: 'Tin nhắn của khách từ mọi kênh' },
      { id: 'chatbots', label: 'Chatbot & Kênh', path: '/chatbots', icon: MessageQuestion, hint: 'Bot trả lời khách, Zalo, Messenger, website…' },
      { id: 'customers', label: 'Khách hàng', path: '/customers', icon: Personalcard, hint: 'Hồ sơ khách, gộp khách nhiều kênh' },
    ],
  },
  {
    label: 'Bộ não',
    items: [
      { id: 'brain', label: 'Quả cầu nơ-ron', path: '/brain', icon: Hierarchy, hint: 'Đồ thị tri thức dạng quả cầu' },
      { id: 'files', label: 'Tệp tin', path: '/files', icon: Folder2, hint: 'Duyệt, sửa, tải file trong brain' },
      { id: 'memory', label: 'Trí nhớ & Tự học', path: '/memory', icon: Lamp, hint: 'Ký ức và tự rút kinh nghiệm' },
    ],
  },
  {
    label: 'Năng lực',
    items: [
      { id: 'agents', label: 'Trợ lý & Quy trình', path: '/agents', icon: Profile2User, hint: 'Trợ lý chuyên trách, quy trình nhiều bước' },
      { id: 'teams', label: 'Đội nhóm', path: '/teams', icon: People, hint: 'Nhiều trợ lý cùng làm một việc' },
      { id: 'skills', label: 'Kỹ năng', path: '/skills', icon: Book1, hint: 'Cách làm viết sẵn cho mọi model' },
      { id: 'improve', label: 'Tự cải tiến', path: '/improve', icon: TrendUp, hint: 'Thử bản tốt hơn cho trợ lý, kỹ năng, đo bằng ca kiểm thử' },
      { id: 'tools', label: 'Công cụ', path: '/tools', icon: Box1, hint: 'Tool và quyền hạn' },
      { id: 'code', label: 'Lập trình', path: '/code', icon: DocumentCode, hint: 'Dự án code, sửa tệp, git, terminal, nhờ AI sửa code' },
      { id: 'terminal', label: 'Terminal', path: '/terminal', icon: Code1, hint: 'Dòng lệnh trên máy chủ' },
    ],
  },
  {
    label: 'Công việc',
    items: [
      { id: 'tasks', label: 'Nhiệm vụ & Lịch', path: '/tasks', icon: Calendar1, hint: 'Kanban chạy nền, việc định kỳ' },
      { id: 'integrations', label: 'Webhook', path: '/integrations', icon: Link21, hint: 'App khác gọi AgentX' },
    ],
  },
  {
    label: 'Kết nối',
    items: [
      { id: 'connections', label: 'Kết nối MCP', path: '/connections', icon: Data, hint: 'Nguồn dữ liệu và công cụ ngoài' },
      { id: 'channels', label: 'Kênh của bạn', path: '/channels', icon: Brodcast, hint: 'Bạn nói chuyện với AgentX qua Telegram' },
      { id: 'models', label: 'Mô hình AI', path: '/models', icon: Cpu, hint: 'Chọn model chính và model nền' },
    ],
  },
  {
    label: 'Hệ thống',
    items: [
      { id: 'usage', label: 'Mức dùng', path: '/usage', icon: ChartSquare, hint: 'Token và chi phí' },
      { id: 'settings', label: 'Cài đặt', path: '/settings', icon: Setting2, hint: 'Tên trợ lý, brain, tự động' },
      { id: 'account', label: 'Tài khoản', path: '/account', icon: User, hint: 'Hồ sơ, mật khẩu, đăng xuất' },
    ],
  },
]

export const ALL_ITEMS = NAV.flatMap((g) => g.items)
