"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { Switch as SwitchPrimitive } from "radix-ui";

function Switch({
  className,
  size = "default",
  ...props
}: React.ComponentProps<typeof SwitchPrimitive.Root> & {
  size?: "sm" | "default";
}) {
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      data-size={size}
      className={cn(
        "peer group/switch inline-flex size-11 shrink-0 items-center justify-center rounded-md outline-none disabled:cursor-not-allowed disabled:opacity-50",
        className,
      )}
      {...props}
    >
      <span
        data-slot="switch-track"
        className="pointer-events-none flex h-[1.15rem] w-8 items-center rounded-full border border-transparent bg-input shadow-xs group-data-[size=sm]/switch:h-3.5 group-data-[size=sm]/switch:w-6 group-data-[state=checked]/switch:bg-brand-fill"
      >
        <SwitchPrimitive.Thumb
          data-slot="switch-thumb"
          className={cn("pointer-events-none block rounded-full ring-0")}
        />
      </span>
    </SwitchPrimitive.Root>
  );
}

export { Switch };
