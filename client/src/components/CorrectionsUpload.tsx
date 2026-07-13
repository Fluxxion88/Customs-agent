import { useState, useRef, DragEvent, ChangeEvent } from 'react';

interface UploadResult {
  upload_id: number;
  rows_total: number;
  matched: number;
  changed: number;
  unmatched: number;
  unmatched_sample: string[];
}

export function CorrectionsUpload() {
  const [result, setResult] = useState<UploadResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  async function handleFile(file: File) {
    setResult(null);
    setError(null);
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const resp = await fetch('/api/upload-corrections', { method: 'POST', body: fd });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
      setResult(data);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  }

  function onClick() { fileInputRef.current?.click(); }
  function onChange(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (f) handleFile(f);
  }
  function onDragOver(e: DragEvent) { e.preventDefault(); setDragOver(true); }
  function onDragLeave(e: DragEvent) { e.preventDefault(); setDragOver(false); }
  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragOver(false);
    const f = e.dataTransfer.files?.[0];
    if (f) handleFile(f);
  }

  return (
    <div className="corrections-upload">
      <div className="dash-section-title">CORRECTIONS UPLOAD</div>
      <div
        className={`corrections-dropzone${dragOver ? ' drag-over' : ''}${uploading ? ' uploading' : ''}`}
        onClick={onClick}
        onDragOver={onDragOver}
        onDragEnter={onDragOver}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".xlsx,.xlsm"
          onChange={onChange}
          style={{ display: 'none' }}
        />
        <div className="corrections-dz-text">
          {uploading ? 'Uploading…' : 'Drop corrected .xlsx here\nor click to upload'}
        </div>
      </div>
      {error && <div className="corrections-error">❌ {error}</div>}
      {result && (
        <div className="corrections-result">
          <div className="stat-line"><span className="label">Total rows</span><span className="value">{result.rows_total}</span></div>
          <div className="stat-line"><span className="label">Matched</span><span className="value">{result.matched}</span></div>
          <div className="stat-line"><span className="label">Changed</span><span className="value changed-value">{result.changed}</span></div>
          <div className="stat-line"><span className="label">Unmatched</span><span className="value unmatched-value">{result.unmatched}</span></div>
          {result.unmatched > 0 && result.unmatched_sample.length > 0 && (
            <div className="stat-line">
              <span className="label">Sample unmatched</span>
              <span className="value sample">{result.unmatched_sample.slice(0, 5).join(', ')}{result.unmatched > 5 ? '…' : ''}</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
