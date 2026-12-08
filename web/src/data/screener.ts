import type { Board, Screener } from "./types";
import { parseBoard } from "./boards";
import fixture from "./fixtures/screener.json";
import { readBoard } from "./source";

// Live source: the published board from Supabase, else the committed
// fixture (src/data/source.ts). The board is checked and projected to the
// typed fields (src/data/boards.ts): nothing else reaches a page, whatever
// the stored board holds, and a wrong-typed board is refused.
export async function getScreener(): Promise<Board<Screener>> {
  const board = await readBoard("screener", fixture);
  return { generatedAt: board.generatedAt, readAt: board.readAt, data: parseBoard.screener(board.data) };
}
