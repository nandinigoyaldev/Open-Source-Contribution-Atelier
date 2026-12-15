import { useParams } from "react-router-dom";
import { JournalEntryEditor } from "../components/journal/JournalEntryEditor";

export function JournalEntryPage() {
  const { entryId } = useParams();
  const id = Number(entryId);

  return (
    <main className="flex justify-center p-6">
      {Number.isInteger(id) && id > 0 ? (
        <JournalEntryEditor entryId={id} />
      ) : (
        <p role="alert" className="font-bold">
          This journal entry link is not valid.
        </p>
      )}
    </main>
  );
}

export default JournalEntryPage;
