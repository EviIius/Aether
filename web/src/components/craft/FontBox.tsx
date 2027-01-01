import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check, ChevronDown } from "lucide-react";
import { fontStack } from "@/components/reader/fonts";
import { Button } from "@/components/ui/button";
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { craftFonts, type CraftFont } from "@/lib/craft";
import { keepFont, offered, recentFonts, type Absent } from "./fonts";

const NONE: CraftFont[] = [];

/** The font where he is in the editor, and the others to choose from: all that are on the Mac. The
 * editor's own list has only those it has been given. */
export function FontBox({
  font,
  absent,
  fonts = NONE,
  disabled,
  onChoose,
  onDone,
}: {
  font?: string;
  absent: Absent[];
  fonts?: CraftFont[];
  disabled?: boolean;
  onChoose: (name: string) => void;
  /** The keyboard goes back into the editor. */
  onDone: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const { usual, all, kinds } = useMemo(() => offered(fonts), [fonts]);
  const recent = useMemo(() => (open ? recentFonts() : []), [open]);
  const choose = (name: string) => {
    keepFont(name);
    setOpen(false);
    onChoose(name);
    onDone(); // Now, and not when the list has gone: he types on.
  };
  const row = (name: string, group: string) => (
    <CommandItem
      key={name}
      // The same font may be in two groups.
      value={`${name} ${group}`}
      className="craft-font"
      onSelect={() => choose(name)}
    >
      <span style={{ fontFamily: fontStack(name) }}>{name}</span>
      {name === font && <Check aria-label="in use" />}
    </CommandItem>
  );
  return (
    <Popover
      open={open}
      onOpenChange={(now) => {
        setOpen(now);
        setTyped("");
      }}
    >
      <PopoverTrigger asChild>
        <Button
          size="sm"
          variant="ghost"
          className="craft-fontbox"
          disabled={disabled}
          aria-label={font ? `Font: ${font}` : "Font"}
        >
          <span>{font || "Font"}</span>
          <ChevronDown aria-hidden />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        sideOffset={6}
        className="craft-fonts"
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          onDone();
        }}
      >
        <Command loop className="bg-transparent">
          <CommandInput
            placeholder="Find a font"
            value={typed}
            onValueChange={setTyped}
          />
          <CommandList className="craft-fontlist">
            <CommandEmpty>No font on this Mac has that name.</CommandEmpty>
            {!typed && recent.length > 0 && (
              <CommandGroup heading="Used last">
                {recent.map((name) => row(name, "last"))}
              </CommandGroup>
            )}
            <CommandGroup heading="Usual in Office">
              {usual.map((name) => row(name, "usual"))}
            </CommandGroup>
            {all.length > 0 && (
              <CommandGroup heading="On this Mac">
                {all.map((name) => row(name, "mac"))}
                {typed && kinds.map((name) => row(name, "mac"))}
              </CommandGroup>
            )}
          </CommandList>
        </Command>
        {absent.length > 0 && !typed && (
          <ul className="craft-absent" aria-label="Fonts this file names">
            {absent.slice(0, 3).map(({ font: name, as, url }) => (
              <li key={name}>
                <span>
                  {name} isn't on this Mac
                  {as ? `, so ${as} stands in` : ""}.
                </span>
                {url && /^https:/.test(url) && (
                  <a href={url} target="_blank" rel="noreferrer">
                    Get it
                  </a>
                )}
              </li>
            ))}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  );
}

export function MacFontBox(
  props: Omit<Parameters<typeof FontBox>[0], "fonts">,
) {
  const { data } = useQuery(craftFonts);
  return <FontBox {...props} fonts={data} />;
}
