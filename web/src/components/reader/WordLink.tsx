import { useId, useState } from "react";
import {
  Check,
  Copy,
  CornerDownRight,
  ExternalLink,
  Link2Off,
  Mail,
  Pencil,
  Phone,
} from "lucide-react";
import { FormSheet } from "@/components/app/FormSheet";
import { IconButton } from "@/components/app/IconButton";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Popover,
  PopoverAnchor,
  PopoverContent,
} from "@/components/ui/popover";
import { useCopyFeedback } from "@/hooks/useCopyFeedback";
import { addressOf, shownAs } from "./links";

/** A link in a document that's looked at, or that's being written. */
export type OpenLink = {
  /** Another one each time. */
  id: number;
  mode: "card" | "form";
  /** What's beside it on the page. */
  near: { getBoundingClientRect: () => DOMRect };
  /** Where it goes. Nothing yet, while it's a new one. */
  address: string;
  /** What's there, if that's a place in the document. */
  place?: string;
  /** What it says, if that can be written, too: not when it's made of words that are selected. */
  words?: string;
  /** It's there already. */
  made?: boolean;
};

type Props = {
  link: OpenLink | null;
  phone: boolean;
  onClose: () => void;
  /** Goes to its place in the document. */
  onGo: () => void;
  onChange: () => void;
  onRemove: () => void;
  onWrite: (address: string, words?: string) => void;
};

/** Where a link in a document goes, beside it, with what can be done to it; and in its place a
 * small form to write one. On a phone the form is a sheet. */
export function WordLink({ link, phone, onClose, ...acts }: Props) {
  // While it closes, it still shows what it did.
  const [last, setLast] = useState(link);
  if (link && link !== last) setLast(link);
  const shown = link ?? last;
  if (!shown) return null;
  const form = shown.mode === "form";
  if (form && phone)
    return (
      <LinkSheet
        key={shown.id}
        {...{ link: shown, open: !!link, onClose, ...acts }}
      />
    );
  return (
    <Popover open={!!link} onOpenChange={(yes) => !yes && onClose()}>
      <PopoverAnchor virtualRef={{ current: shown.near }} />
      <PopoverContent
        key={shown.id}
        aria-label="Link"
        className={form ? "link-form" : "link-card"}
        // A keyboard may be over what's under it.
        side={phone ? "top" : "bottom"}
        align="start"
        sideOffset={6}
        // The caret stays in the text, unless there's something to write here.
        onOpenAutoFocus={(event) => !form && event.preventDefault()}
        onCloseAutoFocus={(event) => event.preventDefault()}
        onMouseDown={(event) => !form && event.preventDefault()}
      >
        {form ? (
          <LinkForm link={shown} {...acts} />
        ) : (
          <Card link={shown} {...acts} />
        )}
      </PopoverContent>
    </Popover>
  );
}

const SIGNS = [
  [/^mailto:/i, Mail],
  [/^tel:/i, Phone],
] as const;

function Card({
  link: { address, place },
  onGo,
  onChange,
  onRemove,
}: Omit<Props, "link" | "phone" | "onClose" | "onWrite"> & { link: OpenLink }) {
  const { copied, copy } = useCopyFeedback();
  const Sign = SIGNS.find(([is]) => is.test(address))?.[1] ?? ExternalLink;
  return (
    <>
      {address ? (
        <a
          href={address}
          target="_blank"
          rel="noopener noreferrer"
          title={address}
        >
          <Sign aria-hidden />
          <span>{shownAs(address)}</span>
        </a>
      ) : (
        <button type="button" disabled={!place} onClick={onGo}>
          <CornerDownRight aria-hidden />
          <span>{place || "A place that isn’t there any more"}</span>
        </button>
      )}
      {address && (
        <IconButton
          label={copied ? "Copied" : "Copy the address"}
          onClick={() => void copy(address.replace(/^(mailto|tel):/i, ""))}
        >
          {copied ? <Check /> : <Copy />}
        </IconButton>
      )}
      <IconButton label="Change the link" onClick={onChange}>
        <Pencil />
      </IconButton>
      <IconButton label="Remove the link" onClick={onRemove}>
        <Link2Off />
      </IconButton>
    </>
  );
}

type Writes = Pick<Props, "onRemove" | "onWrite">;

/** What a link says and where it goes, as they're written. */
function useLink(
  { address, place, words, made }: OpenLink,
  { onRemove, onWrite }: Writes,
) {
  const [to, setTo] = useState(address);
  const [said, setSaid] = useState(words ?? "");
  const [tried, setTried] = useState(false);
  const goes = addressOf(to);
  const write = () => {
    setTried(true);
    if (goes) onWrite(goes, words === undefined ? undefined : said.trim());
  };
  const wrong = tried && !goes;
  const fields = (
    <LinkFields
      {...{ to, setTo, said, setSaid, wrong, place }}
      worded={words !== undefined}
    />
  );
  const buttons = (size?: "sm") => (
    <>
      {made && (
        <Button type="button" variant="ghost" size={size} onClick={onRemove}>
          Remove
        </Button>
      )}
      <Button type="submit" size={size}>
        {made ? "Save" : "Add link"}
      </Button>
    </>
  );
  return { fields, write, buttons };
}

function LinkFields({
  to,
  setTo,
  said,
  setSaid,
  worded,
  wrong,
  place,
}: {
  to: string;
  setTo: (to: string) => void;
  said: string;
  setSaid: (said: string) => void;
  worded: boolean;
  wrong: boolean;
  place?: string;
}) {
  const id = useId();
  const says = wrong
    ? to.trim()
      ? "That isn’t an address a link can go to."
      : "Where should it go?"
    : !to && place && `Now it goes to “${place}” in this document.`;
  return (
    <div className="link-fields">
      <label htmlFor={`${id}to`}>Address</label>
      <Input
        id={`${id}to`}
        data-first
        value={to}
        placeholder="example.com or name@example.com"
        inputMode="url"
        enterKeyHint="done"
        autoCapitalize="none"
        autoComplete="off"
        autoCorrect="off"
        spellCheck={false}
        aria-invalid={wrong || undefined}
        aria-describedby={says ? `${id}says` : undefined}
        onChange={(event) => setTo(event.target.value)}
      />
      {says && (
        <p id={`${id}says`} role={wrong ? "alert" : undefined}>
          {says}
        </p>
      )}
      {worded && (
        <>
          <label htmlFor={`${id}said`}>Text</label>
          <Input
            id={`${id}said`}
            value={said}
            placeholder="As the address"
            autoComplete="off"
            onChange={(event) => setSaid(event.target.value)}
          />
        </>
      )}
    </div>
  );
}

function LinkForm({ link, ...writes }: Writes & { link: OpenLink }) {
  const { fields, write, buttons } = useLink(link, writes);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        write();
      }}
    >
      {fields}
      <footer>{buttons("sm")}</footer>
    </form>
  );
}

function LinkSheet({
  link,
  open,
  onClose,
  ...writes
}: Writes & Pick<Props, "onClose"> & { link: OpenLink; open: boolean }) {
  const { fields, write, buttons } = useLink(link, writes);
  return (
    <FormSheet
      open={open}
      title={link.made ? "Change the link" : "Link"}
      description="Where the link goes, and what it says"
      from={() => null}
      onClose={onClose}
      onSubmit={write}
      foot={buttons()}
    >
      {fields}
    </FormSheet>
  );
}
