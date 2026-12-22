import type { ReactNode } from "react";
import { useUI } from "@/stores/ui";
import { Sidebar } from "./Sidebar";
import { SheetHead } from "./SheetHead";
import {
  Sheet,
  SheetContent,
  SheetTitle,
  SheetDescription,
} from "@/components/ui/sheet";
import {
  Drawer,
  DrawerContent,
  DrawerTitle,
  DrawerDescription,
} from "@/components/ui/drawer";
export function Panels({
  ui,
  wide,
  phone,
  panel,
  list,
  chat = true,
}: {
  ui: ReturnType<typeof useUI.getState>;
  wide: boolean;
  phone: boolean;
  panel: ReactNode;
  list: ReactNode;
  chat?: boolean;
}) {
  return (
    <>
      {chat && ui.panel && wide && (
        <aside data-slot="side-panel" className="chat-panel">
          {panel}
        </aside>
      )}
      <Sheet open={ui.sidebar} onOpenChange={(sidebar) => ui.set({ sidebar })}>
        <SheetContent
          side="left"
          className="side-over p-0"
          showCloseButton={false}
        >
          <SheetTitle className="sr-only">Chat history</SheetTitle>
          <SheetDescription className="sr-only">
            Your saved conversations
          </SheetDescription>
          <Sidebar history={list} close={() => ui.set({ sidebar: false })} />
        </SheetContent>
      </Sheet>
      {chat &&
        !wide &&
        (phone ? (
          <Drawer open={ui.panel} onOpenChange={(panel) => ui.set({ panel })}>
            <DrawerContent className="drawer-sheet">
              <SheetHead
                onClose={() => ui.set({ panel: false })}
                closeLabel="Close chat controls"
              >
                <DrawerTitle>Chat controls</DrawerTitle>
                <DrawerDescription className="sr-only">
                  How this chat thinks and answers
                </DrawerDescription>
              </SheetHead>
              <div className="min-h-0 overflow-y-auto">{panel}</div>
            </DrawerContent>
          </Drawer>
        ) : (
          <Sheet open={ui.panel} onOpenChange={(panel) => ui.set({ panel })}>
            <SheetContent
              className="overflow-y-auto p-0"
              showCloseButton={false}
            >
              <SheetTitle className="sr-only">Chat controls</SheetTitle>
              <SheetDescription className="sr-only">
                How this chat thinks and answers
              </SheetDescription>
              {panel}
            </SheetContent>
          </Sheet>
        ))}
    </>
  );
}
