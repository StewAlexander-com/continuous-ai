"""Start the opt-in shadow preview using a dedicated, synthetic local profile."""
import os
from pathlib import Path


def start(*, selection=False, remediation=False):
    os.umask(0o077)
    root = Path(__file__).resolve().parent
    path = root/(".aida-test-db-phase-c-demo" if selection else ".aida-test-db-phase-b-demo")
    if remediation:
        path=root/".aida-test-db-remediation"
    os.environ["AIDA_GAME_PREVIEW"]="1" if remediation else "0"
    os.environ["AIDA_SELECTION_PREVIEW"]="1" if selection else "0"
    os.environ.update(SEEDLING_DB_PATH=str(path),AIDA_SHADOW_REVIEW="1")
    import bootstrap
    import memory_service
    import storage
    from admission import Shadow
    from filelock import Timeout
    from schemas import ContextState, DeliberatedBelief

    if storage._DB_PATH.resolve() != path.resolve() or path.is_symlink():
        raise ValueError("Preview needs its own local database.")
    try:
        with memory_service.lock():
            storage.init_db()
            state=storage.load_latest()
            if state is None:
                state=ContextState()
                state.beliefs.beliefs.append(DeliberatedBelief(
                    text="Demo quote: I prefer daily updates.",source="document:1234abcd",
                    source_thread_id="sample-document"))
                storage.save_context_state(state)
            ledger=Shadow(path.parent/(path.name+".shadow")/"decisions.sqlite",state.profile_id,example=True)
            if not ledger.view()["version"]:
                def submit(op,**values):
                    result=ledger.apply(dict(profile=state.profile_id,version=ledger.view()["version"],
                                             op=op,**values))
                    return result["events"][-1]["ref"]
                reports=submit("preference",scope="Project updates",property="Schedule",value="Every Monday")
                submit("preference",scope="Incident reports",property="Schedule",value="Every Friday")
                if remediation:
                    for scope,prop,value in (("Lab","Port","9090"),("Production","Port","443"),
                                             ("Flight notes","Format","Bullet points"),
                                             ("Budget review","Schedule","Every Wednesday")):
                        submit("preference",scope=scope,property=prop,value=value)
                template=submit("hypothesis",scope="Project updates",property="Template",
                                value="Include a Monday checklist",supports=[[reports]])
                submit("review",target=template,challenge={
                    "reason":"The example checklist follows the selected weekly schedule.",
                    "alternative":"Some project updates may not need a checklist.",
                    "reopen":"Review again when the schedule changes."})
                submit("hypothesis",scope="Project updates",property="Reminder",
                       value="Prepare a draft on Sunday",supports=[[reports]])
    except Timeout:
        pass  # bootstrap will ask the existing server to open another tab
    print("Phase D remediation" if remediation else "Phase C" if selection else "Phase B",
          "• separate sample profile • review decisions never enter chat.")
    return bootstrap.main(["web","--model","llama3.2:latest"])


if __name__=="__main__":
    start()
