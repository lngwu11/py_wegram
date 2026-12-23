"use client";

import Link from "next/link";
import { Badge } from "@/components/ui";

const ITEMS = [
  { id: "contacts", href: "/contacts/", label: "联系人" },
  { id: "groups", href: "/groups/", label: "群聊" },
  { id: "friends", href: "/friends/", label: "新的朋友" },
] as const;

/** PC 端通讯录分区切换；移动端由通讯录首页的入口进入 */
export function ContactsSwitch({ active, badge = 0 }: { active: (typeof ITEMS)[number]["id"]; badge?: number }) {
  return (
    <div className="hidden shrink-0 px-3 pb-2 md:block">
      <div className="grid grid-cols-3 rounded-md bg-[#e2e2e2] p-0.5 text-xs">
        {ITEMS.map((item) => (
          <Link
            key={item.id}
            href={item.href}
            className={`relative rounded-[5px] py-1.5 text-center ${active === item.id ? "bg-white text-ink shadow-sm" : "text-muted hover:text-ink"}`}
          >
            {item.label}
            {item.id === "friends" && badge > 0 && (
              <span className="absolute -right-1 -top-1.5">
                <Badge count={badge} />
              </span>
            )}
          </Link>
        ))}
      </div>
    </div>
  );
}
