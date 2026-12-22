import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { api, type Detail, type RunResponse } from "@/lib/api";
import type { components } from "@/lib/api-types";
import type { Brief } from "@/lib/brief";
import { attachRun } from "@/lib/sse";
import { workingPhase } from "@/lib/status-words";
import { useRuns } from "@/stores/runs";
import { whatWentWrong } from "./useTasks";

/** The daily brief as it stands, following along live while one is being made. */
export function useBrief(preview?: Brief) {
  const query = useQueryClient();
  const state = useQuery({
    queryKey: ["brief"],
    queryFn: () => api<Brief>("/brief"),
    enabled: !preview,
  });
  const brief = preview ?? state.data;
  const latest = brief?.latest ?? undefined;
  const run = useRuns((all) =>
    latest
      ? Object.values(all.runs).find(
          (one) => one.message.id === latest.message.id,
        )
      : undefined,
  );
  const missing =
    !preview && latest?.message.status === "streaming" && !run
      ? latest.message
      : undefined;
  useEffect(() => {
    if (!missing) return;
    let gone = false;
    // Started somewhere else, or before this page was open: join it.
    const join = async () => {
      const active = await api<components["schemas"]["ActiveRun"][]>(
        "/runs/active",
      ).catch(() => []);
      if (gone) return;
      const found = active.find(
        (one) => one.assistant_message_id === missing.id,
      );
      if (found) attachRun(found.run_id, found.chat_id, missing, query);
      else void query.invalidateQueries({ queryKey: ["brief"] });
    };
    void join();
    const timer = setInterval(() => void join(), 3000);
    return () => {
      gone = true;
      clearInterval(timer);
    };
    // One message is joined once; its snapshot doesn't matter.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [missing?.id, query]);
  return {
    brief,
    message: run?.message ?? latest?.message,
    sources: run?.sources ?? latest?.sources ?? [],
    /** What a brief being made waits for: its turn, or the model. */
    phase: run
      ? workingPhase(run.message, run.stage, run.steps, run.position)
      : null,
  };
}

/** Ask something in a chat from anywhere, and go there to read the answer. */
export function useAskIn() {
  const query = useQueryClient();
  const navigate = useNavigate();
  return async (chatId: string, question: string) => {
    try {
      const { chat } = await api<Detail>("/chats/" + chatId);
      const response = await api<RunResponse>(`/chats/${chatId}/messages`, {
        content: question,
        parent_id: chat.current_leaf_id ?? null,
        web: chat.web_enabled,
      });
      await query.invalidateQueries({ queryKey: ["chat", chatId] });
      attachRun(response.run_id, chatId, response.assistant_message, query);
      void navigate("/c/" + chatId);
      return true;
    } catch (error) {
      toast.error(whatWentWrong(error));
      return false;
    }
  };
}
