import { warnedSubnets, type Warned } from "@/lib/screener";
import { getScreener } from "./screener";

/**
 * The subnets that carry the owner share warning, from the screener
 * board: netuid to the warning's words. Every page that names a subnet
 * reads it, so the dot after a name is the same fact everywhere.
 */
export async function getWarned(): Promise<Warned> {
  return warnedSubnets((await getScreener()).data.rows);
}
