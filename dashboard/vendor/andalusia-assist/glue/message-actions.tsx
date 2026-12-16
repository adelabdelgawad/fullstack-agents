import { createContext, useContext, type ComponentProps, type ReactNode } from "react";
import { AssistantActions as OriginalActions } from "../upstream/components/chat/message-actions";
export { ACTION, SentUserMessage } from "../upstream/components/chat/message-actions";

export const ReplyExtras = createContext<(id: string) => ReactNode>(() => null);

export function AssistantActions(props: ComponentProps<typeof OriginalActions>) {
  const extra = useContext(ReplyExtras);
  return (
    <>
      <OriginalActions {...props} />
      {extra(props.message.id)}
    </>
  );
}
