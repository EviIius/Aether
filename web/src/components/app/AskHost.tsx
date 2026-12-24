import { useOverlaySession } from "@/hooks/useOverlaySession";
import { useAsking } from "@/lib/ask";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";

/** Shows the question `ask()` is waiting on. One for the whole app. */
export function AskHost() {
  const asking = useAsking((state) => state.asking);
  const session = useOverlaySession(asking, String(asking?.key));
  const question = session.value;
  if (!question) return null;
  return (
    <AlertDialog
      key={session.sequence}
      open={session.open}
      onOpenChange={(open) => {
        if (!open) question.answer(false);
      }}
    >
      <AlertDialogContent
        inert={!session.open}
        {...(question.text ? {} : { "aria-describedby": undefined })}
      >
        <AlertDialogTitle>{question.title}</AlertDialogTitle>
        {question.text && (
          <AlertDialogDescription>{question.text}</AlertDialogDescription>
        )}
        <AlertDialogFooter>
          <AlertDialogCancel>{question.other ?? "Cancel"}</AlertDialogCancel>
          <AlertDialogAction
            variant={question.danger ? "destructive" : "default"}
            onClick={() => question.answer(true)}
          >
            {question.confirm}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
