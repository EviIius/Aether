import { FileDrafts } from "@/components/chat/FileDrafts";
import { LookOf } from "@/components/chat/looks";
import { look, STEPS } from "./steps";

/** Steps a model did on pictures and PDFs (SPEC §F28), waiting, kept and gone. Invented, and drawn
 * here. */
export function StepsPreview() {
  return (
    <LookOf.Provider value={look}>
      <div className="mx-auto grid max-w-3xl gap-8 p-4 sm:p-8">
        <h1 className="text-lg font-medium">
          Pictures and PDFs · invented files
        </h1>
        {STEPS.map(([name, said, draft]) => (
          <section key={name} aria-label={name} data-slot="steps-sample">
            <h2 className="mb-3 text-sm text-fg-2">{name}</h2>
            <p className="mb-4">{said}</p>
            <FileDrafts
              messageId={draft.message_id}
              made={1}
              preview={[draft]}
            />
          </section>
        ))}
      </div>
    </LookOf.Provider>
  );
}
