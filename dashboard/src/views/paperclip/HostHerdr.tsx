import { focusNode, useStore } from "../../store";
import { HerdrView } from "../HerdrView";

export function HostHerdr() {
  const nodes = useStore((s) => s.nodes);
  const node = useStore((s) => s.node);
  return <div className="host-herdr">
    <div className="office-agent-actions" aria-label="Herdr host">
      {[{ id: "", label: "This host" }, ...nodes].map((host) => <button key={host.id} type="button" aria-pressed={node === host.id} onClick={() => focusNode(host.id)}>{host.label}</button>)}
    </div>
    <HerdrView key={node} active />
  </div>;
}
