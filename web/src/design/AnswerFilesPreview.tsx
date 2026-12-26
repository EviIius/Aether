import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AnswerFiles } from "@/components/chat/AnswerFiles";
import { fileRef } from "@/lib/files";
import { answerFileStates } from "./AgentPreview";
import deck from "./fixtures/deck.json";

/** What's under an answer that's a document, a workbook or a presentation. The slides are what the
 * server's own reader says of the file it makes from that answer. */
export function AnswerFilesPreview() {
  const client = useQueryClient();
  useState(() => {
    const key = ["file-model", fileRef.answer("design-deck", "pptx")];
    client.setQueryDefaults(key, { staleTime: Infinity, gcTime: Infinity });
    client.setQueryData(key, deck.model);
    return true;
  });
  return (
    <section className="design-card mb-8" aria-label="Answer files">
      <h2 className="mb-2 text-lg font-medium">
        Files from answers · Word, Excel and PowerPoint
      </h2>
      <p className="mb-4 text-sm text-fg-3">
        Under meeting notes, and answers whose question asked for a file. Made
        from the answer when opened or downloaded, and called after its title
        and its day.
      </p>
      {answerFileStates.map(([name, message]) => (
        <div key={name} className="mb-5">
          <p className="meta mb-1">{name}</p>
          <AnswerFiles message={message} />
        </div>
      ))}
    </section>
  );
}
