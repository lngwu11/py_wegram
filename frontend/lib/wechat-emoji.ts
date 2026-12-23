/** 微信内置表情。图片来自 xxk8/wechat-emojis，文件名就是方括号里的名字。 */

export type EmojiGroup = {
  id: string;
  label: string;
  names: string[];
};

export const EMOJI_GROUPS: EmojiGroup[] = [
  {
    id: "face",
    label: "表情",
    names: [
      "微笑", "撇嘴", "色", "发呆", "得意", "流泪", "害羞", "闭嘴", "睡", "大哭",
      "尴尬", "发怒", "调皮", "呲牙", "惊讶", "难过", "囧", "抓狂", "吐", "偷笑",
      "愉快", "白眼", "傲慢", "困", "惊恐", "憨笑", "悠闲", "咒骂", "疑问", "嘘",
      "晕", "衰", "骷髅", "敲打", "再见", "擦汗", "抠鼻", "鼓掌", "坏笑", "右哼哼",
      "鄙视", "委屈", "快哭了", "阴险", "亲亲", "可怜", "笑脸", "生病", "脸红", "破涕为笑",
      "恐惧", "失望", "无语", "嘿哈", "捂脸", "机智", "皱眉", "耶", "吃瓜", "加油",
      "汗", "天啊", "Emm", "社会社会", "旺柴", "好的", "打脸", "哇", "翻白眼", "666",
      "让我看看", "叹气", "苦涩", "裂开", "奸笑",
    ],
  },
  { id: "gesture", label: "手势", names: ["握手", "胜利", "抱拳", "勾引", "拳头", "OK", "合十", "强", "拥抱", "弱"] },
  { id: "animal", label: "动物", names: ["猪头", "跳跳", "发抖", "转圈"] },
  { id: "blessing", label: "祝福", names: ["庆祝", "礼物", "红包", "發", "福", "烟花", "爆竹"] },
  {
    id: "other",
    label: "其他",
    names: ["嘴唇", "爱心", "心碎", "啤酒", "咖啡", "蛋糕", "凋谢", "菜刀", "炸弹", "便便", "太阳", "月亮", "玫瑰"],
  },
];

const DIR: Record<string, string> = {};
for (const group of EMOJI_GROUPS) {
  for (const name of group.names) DIR[name] = group.id;
}

export function emojiSrc(name: string) {
  const key = name;
  const dir = DIR[key];
  if (!dir) return "";
  return "/wechat-emojis/" + dir + "/" + encodeURIComponent(key) + ".png";
}

export function emojiToken(name: string) {
  return "[" + name + "]";
}

const TOKEN = /\[([^\[\]]{1,12})\]/g;

export type EmojiPart = { type: "text"; value: string } | { type: "emoji"; name: string; src: string };

export function splitEmoji(text: string): EmojiPart[] {
  const parts: EmojiPart[] = [];
  if (!text) return parts;
  let last = 0;
  TOKEN.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = TOKEN.exec(text))) {
    const src = emojiSrc(match[1]);
    if (!src) continue;
    if (match.index > last) parts.push({ type: "text", value: text.slice(last, match.index) });
    parts.push({ type: "emoji", name: match[1], src });
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push({ type: "text", value: text.slice(last) });
  return parts;
}

/** 整条消息只有表情（可夹空白）时，微信不套气泡、图更大 */
export function emojiOnly(text: string) {
  const parts = splitEmoji(text);
  if (!parts.some((part) => part.type === "emoji")) return false;
  return parts.every((part) => part.type === "emoji" || !part.value.trim());
}

const RECENT_KEY = "wegram-emoji-recent";

export function readRecent(): string[] {
  try {
    const raw = localStorage.getItem(RECENT_KEY);
    const list = raw ? (JSON.parse(raw) as unknown) : [];
    if (!Array.isArray(list)) return [];
    return list.filter((name) => typeof name === "string" && emojiSrc(name)).slice(0, 16);
  } catch {
    return [];
  }
}

export function rememberEmoji(name: string) {
  const next = [name, ...readRecent().filter((item) => item !== name)].slice(0, 16);
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(next));
  } catch {
    /* ignore */
  }
  return next;
}
