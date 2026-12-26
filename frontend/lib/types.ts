export type LoginFlow = {
  phase?: string;
  step?: string;
  message?: string;
  uuid?: string;
  qrBase64?: string;
  needCode?: boolean;
  officialUrl?: string;
  scanStatus?: number | null;
  updatedAt?: number;
  wxid?: string;
  deviceId?: string;
};

export type GuardState = {
  recovering?: boolean;
  lastTrigger?: number;
};

export type AccountItem = {
  id: string;
  wxid: string;
  baseurl: string;
  deviceId: string;
  ntfyUrl?: string;
  receiveMessages?: boolean;
  login: string | null;
  pending?: boolean;
};

export type DetachedAccount = {
  id: string;
  wxid: string;
  pending?: boolean;
};

export type AccountsPayload = {
  current: string;
  multi: boolean;
  items: AccountItem[];
  detached?: DetachedAccount[];
};

export type StatusPayload = {
  account?: string;
  accounts?: AccountItem[];
  wxid: string;
  avatar?: string;
  baseurl: string;
  port: number;
  callback: string;
  login: string | null;
  lastHeartbeat: string;
  queue: number;
  deviceId: string;
  receiveMessages?: boolean;
  flow: LoginFlow;
  guard?: GuardState;
  sync?: {
    lastTs?: number;
    contacts?: string;
    groups?: string;
    running?: boolean;
    reason?: string;
    message?: string;
  };
};

export type MessageRich = {
  kind: "emoji" | "link" | "quote" | "hongbao" | "system" | "video" | string;
  text?: string;
  desc?: string;
  url?: string;
  mediaUrl?: string;
  md5?: string;
  title?: string;
  thumb?: string;
  author?: string;
  ref?: string;
  sendId?: string;
  links?: { name: string }[];
  duration?: number;
  width?: number;
  height?: number;
};

export type MessageItem = {
  msg_id: string;
  msg_type?: string;
  from_wxid: string;
  to_wxid: string;
  sender_wxid: string;
  sender_name: string;
  contact_name: string;
  create_time: number;
  text: string;
  mediaUrl?: string;
  avatar?: string;
  rich?: MessageRich;
};

export type Conversation = {
  peer: string;
  title: string;
  text: string;
  create_time: number;
  total: number;
  unread?: number;
  kind?: "group" | "private" | "official";
  sender_name?: string;
  customName?: string;
  groupName?: string;
  avatar?: string;
};

export type Contact = {
  wxId: string;
  name: string;
  isGroup: boolean;
  isReceive: boolean;
  alias?: string;
  nickname?: string;
  labelIds?: string;
  avatar?: string;
};

export type GroupRow = {
  id: string;
  groupName: string;
  customName: string;
  count: number;
  avatar?: string;
};

export type PluginItem = {
  id: string;
  name: string;
  enabled: boolean;
  config: Record<string, unknown>;
};
