import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { whatWentWrong } from "@/hooks/useTasks";
import { api, type Chat, type RunResponse } from "@/lib/api";
import { attachRun } from "@/lib/sse";
import { useFreshRows } from "@/stores/fresh";

/** Ask about all recordings, in a new chat, and go there to read the answer. */
export function useAskMeetings() {
  const query = useQueryClient();
  const navigate = useNavigate();
  return async (question: string) => {
    let chat: Chat | undefined;
    try {
      chat = await api<Chat>("/chats", { web_enabled: false });
      const response = await api<RunResponse>(`/chats/${chat.id}/messages`, {
        content: question,
        parent_id: null,
        web: false,
        tool: "recordings",
      });
      for (const row of [response.user_message, response.assistant_message])
        if (row) useFreshRows.getState().add(row.id);
      void navigate("/c/" + chat.id, { flushSync: true });
      attachRun(response.run_id, chat.id, response.assistant_message, query);
      void query.invalidateQueries({ queryKey: ["chat", chat.id] });
      void query.invalidateQueries({ queryKey: ["chats"] });
      return true;
    } catch (error) {
      // Nothing was asked, so nothing stays behind.
      if (chat) void api(`/chats/${chat.id}`, undefined, "DELETE");
      toast.error(whatWentWrong(error));
      return false;
    }
  };
}
