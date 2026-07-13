import { memo, useEffect, useRef, useState } from 'react';

type SaveState = 'idle' | 'pending' | 'saving' | 'saved' | 'error';

interface Props {
  itemId: number;
  columnIndex: number;
  initialValue: string | number | null | undefined;
  isCodeColumn: boolean;
  onSaved?: (value: string | null, isCode: boolean, wasChanged: boolean, oldValue?: string) => void;
}

const DEBOUNCE_MS = 1500;

function valueToString(v: string | number | null | undefined): string {
  if (v === null || v === undefined) return '';
  return String(v);
}

function isCodeValid(value: string): boolean {
  const trimmed = value.trim();
  if (trimmed === '') return true;
  return /^\d{10}$/.test(trimmed);
}

function EditableCellInner({ itemId, columnIndex, initialValue, isCodeColumn, onSaved }: Props) {
  const [value, setValue] = useState(valueToString(initialValue));
  const [saveState, setSaveState] = useState<SaveState>('idle');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const dispatchIdRef = useRef(0);
  const debounceRef = useRef<number | null>(null);
  const initialRef = useRef(valueToString(initialValue));

  useEffect(() => {
    const newInit = valueToString(initialValue);
    initialRef.current = newInit;
    setValue(newInit);
    setSaveState('idle');
    setErrorMsg(null);
  }, [initialValue]);

  function scheduleSave(newValue: string) {
    if (debounceRef.current) {
      clearTimeout(debounceRef.current);
    }
    setSaveState('pending');
    debounceRef.current = window.setTimeout(() => {
      void doSave(newValue);
    }, DEBOUNCE_MS);
  }

  async function doSave(currentValue: string) {
    if (isCodeColumn && !isCodeValid(currentValue)) {
      setSaveState('error');
      setErrorMsg('Code must be 10 digits');
      return;
    }

    const myDispatch = ++dispatchIdRef.current;
    setSaveState('saving');
    setErrorMsg(null);

    try {
      const resp = await fetch(`/api/items/${itemId}/cell`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          column_index: columnIndex,
          value: currentValue.trim() === '' ? null : currentValue,
        }),
      });

      if (myDispatch !== dispatchIdRef.current) return;

      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        throw new Error(data.detail || `HTTP ${resp.status}`);
      }

      const data = await resp.json();
      const prevValue = initialRef.current;
      initialRef.current = currentValue;
      setSaveState('saved');
      onSaved?.(currentValue, data.is_code_column, data.was_changed, prevValue);

      setTimeout(() => {
        if (dispatchIdRef.current === myDispatch) {
          setSaveState('idle');
        }
      }, 1500);
    } catch (e: unknown) {
      if (myDispatch !== dispatchIdRef.current) return;
      setSaveState('error');
      setErrorMsg(e instanceof Error ? e.message : String(e));
    }
  }

  function onChange(e: React.ChangeEvent<HTMLInputElement>) {
    setValue(e.target.value);
    scheduleSave(e.target.value);
  }

  function onBlur() {
    if (debounceRef.current) {
      clearTimeout(debounceRef.current);
      debounceRef.current = null;
      if (value !== initialRef.current) {
        void doSave(value);
      }
    }
  }

  const isInvalid = isCodeColumn && value.trim() !== '' && !isCodeValid(value);
  const isUrl = /^https?:\/\//i.test(value.trim());

  return (
    <div className={`editable-cell ${isCodeColumn ? 'is-code-col' : ''} ${saveState} ${isInvalid ? 'invalid' : ''}`}>
      <input
        type="text"
        value={value}
        onChange={onChange}
        onBlur={onBlur}
        title={errorMsg || ''}
        spellCheck={false}
      />
      {isUrl && (
        <a
          href={value.trim()}
          target="_blank"
          rel="noopener noreferrer"
          className="cell-link-icon"
          title="Открыть в новой вкладке"
          onClick={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >↗</a>
      )}
      <span className="cell-indicator">
        {saveState === 'pending' && <span className="dot dot-pending">·</span>}
        {saveState === 'saving' && <span className="dot dot-saving">⋯</span>}
        {saveState === 'saved' && <span className="dot dot-saved">✓</span>}
        {saveState === 'error' && <span className="dot dot-error" title={errorMsg || ''}>!</span>}
      </span>
    </div>
  );
}

function arePropsEqual(prev: Props, next: Props): boolean {
  return (
    prev.itemId === next.itemId &&
    prev.columnIndex === next.columnIndex &&
    prev.initialValue === next.initialValue &&
    prev.isCodeColumn === next.isCodeColumn &&
    prev.onSaved === next.onSaved
  );
}

export const EditableCell = memo(EditableCellInner, arePropsEqual);
