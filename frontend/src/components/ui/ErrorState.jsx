import { errMsg } from "../../utils/errors";

export default function ErrorState({ error, onRetry }) {
  return (
    <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800" role="alert">
      <p className="font-medium">Could not load data</p>
      <p className="mt-1">{typeof error === "string" ? error : errMsg(error)}</p>
      {onRetry && (
        <button onClick={onRetry} className="mt-3 rounded-lg bg-rose-600 px-3 py-1.5 text-white hover:bg-rose-700">
          Retry
        </button>
      )}
    </div>
  );
}
