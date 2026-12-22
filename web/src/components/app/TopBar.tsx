import { SlidersHorizontal, Ellipsis } from "lucide-react";
import { MenuLines } from "./MenuLines";
import { useUI } from "@/stores/ui";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { IconButton } from "./IconButton";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { toast } from "sonner";
export function TopBar() {
  const { set } = useUI();
  const desktop = useMediaQuery("(min-width: 1024px)");
  return (
    <>
      <header className="topbar">
        {!desktop && (
          <IconButton
            label="Open sidebar"
            onClick={() => set({ sidebar: true })}
          >
            <MenuLines />
          </IconButton>
        )}
        <span className="topbar-title">A clearer way to learn</span>
        <div className="flex shrink-0 items-center">
          <IconButton
            label="Chat controls"
            onClick={() => set({ panel: !useUI.getState().panel })}
          >
            <SlidersHorizontal />
          </IconButton>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <IconButton label="Chat actions">
                <Ellipsis />
              </IconButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {["Rename", "Pin", "Export", "Delete"].map((action) => (
                <DropdownMenuItem
                  key={action}
                  onSelect={() =>
                    toast(
                      "Design preview · open the main app to manage saved chats",
                    )
                  }
                >
                  {action}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </header>
    </>
  );
}
