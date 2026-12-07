import type { Board, Upgrades } from "./types";
import { parseBoard } from "./boards";
import fixture from "./fixtures/upgrades.json";
import { readBoard } from "./source";

// Live source: the published board from Supabase, else the committed
// fixture (src/data/source.ts). The board is checked and projected to the
// typed fields (src/data/boards.ts): nothing else reaches a page, whatever
// the stored board holds, and a wrong-typed board is refused.
export async function getUpgrades(): Promise<Board<Upgrades>> {
  const board = await readBoard("upgrades", fixture);
  return { generatedAt: board.generatedAt, readAt: board.readAt, data: parseBoard.upgrades(board.data) };
}
