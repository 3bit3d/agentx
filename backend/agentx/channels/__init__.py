"""Customer channels. ``CHANNELS`` maps a channel id to its implementation."""
from agentx.channels.base import Channel, ChannelError, Inbound, split_text
from agentx.channels.hooks import InstagramChannel, LarkChannel, MessengerChannel, ThreadsChannel
from agentx.channels.more import ApiChannel, WeChatChannel, WhatsAppChannel
from agentx.channels.simple import DiscordChannel, SlackChannel, TelegramChannel, WebChannel
from agentx.channels.zalo import ZaloBotChannel, ZaloOAChannel
from agentx.channels.zalo_personal import ZaloPersonalChannel

CHANNELS: dict[str, Channel] = {c.id: c for c in (
    WebChannel(), ZaloPersonalChannel(), ZaloBotChannel(), ZaloOAChannel(), MessengerChannel(), InstagramChannel(), WhatsAppChannel(), TelegramChannel(),
    DiscordChannel(), SlackChannel(), LarkChannel(), ThreadsChannel(), WeChatChannel(), ApiChannel())}

__all__ = ["CHANNELS", "Channel", "ChannelError", "Inbound", "split_text"]
