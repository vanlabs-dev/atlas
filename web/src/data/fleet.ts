import type { Board, Fleet } from "./types";
import { parseBoard } from "./boards";
import fixture from "./fixtures/fleet.json";
import { readBoard } from "./source";

// Live source: the published board from Supabase, else the committed
// fixture (src/data/source.ts). The board is checked and projected to the
// typed fields (src/data/boards.ts): nothing else reaches a page, whatever
// the stored board holds, and a wrong-typed board is refused.
export async function getFleet(): Promise<Board<Fleet>> {
  const board = await readBoard("fleet", fixture);
  return { generatedAt: board.generatedAt, readAt: board.readAt, data: parseBoard.fleet(board.data) };
}
