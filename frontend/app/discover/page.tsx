"use client";

import { Gift, Puzzle } from "lucide-react";
import { Body, Cell, CellGroup, IconTile, Page } from "@/components/ui";

export default function DiscoverPage() {
  return (
    <Page title="发现">
      <Body>
        <CellGroup>
          <Cell href="/hongbao/" icon={<IconTile bg="#fa5151"><Gift size={18} /></IconTile>} label="红包记录" />
        </CellGroup>
        <CellGroup>
          <Cell href="/plugins/" icon={<IconTile bg="#2782d7"><Puzzle size={18} /></IconTile>} label="插件" />
        </CellGroup>
      </Body>
    </Page>
  );
}
