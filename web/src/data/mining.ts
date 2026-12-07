import type { Board, MiningRow } from "./types";
import { parseBoard } from "./boards";
import fixture from "./fixtures/mining.json";
import { readBoard } from "./source";

// Live source: the published board from Supabase, else the committed
// fixture (src/data/source.ts). The board is checked and projected to the
// typed fields (src/data/boards.ts): nothing else reaches a page, whatever
// the stored board holds, and a wrong-typed board is refused.
export async function getMining(): Promise<Board<MiningRow[]>> {
  const board = await readBoard("mining", fixture);
  return { generatedAt: board.generatedAt, readAt: board.readAt, data: parseBoard.mining(board.data) };
}
