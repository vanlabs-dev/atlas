import Image from "next/image";
import { initial, type LogoRef } from "@/data/logos-core";

/**
 * A subnet's logo before its name (DESIGN.md, "Subnet logos"). The image
 * comes from this site's own origin. A subnet with no logo shows the
 * first letter of its name on the same tile, so a list keeps one left
 * edge. Decoration: the name is beside it, so it is hidden from
 * assistive technology. A `b`, not a span: the phone lists style the
 * spans of a name cell.
 */
export function SubnetLogo({ netuid, name, logo, size = 20 }: { netuid: number; name: string | null | undefined; logo: LogoRef | undefined; size?: number }) {
  if (!logo) {
    return (
      <b className="sn-logo" data-logo="none" data-logo-of={netuid} aria-hidden="true">
        {initial(name)}
      </b>
    );
  }
  return (
    <b className="sn-logo" data-logo={logo.svg ? "svg" : "image"} data-logo-of={netuid} aria-hidden="true">
      <Image src={logo.path} alt="" width={size} height={size} unoptimized={logo.svg} loading="lazy" decoding="async" draggable={false} />
    </b>
  );
}
