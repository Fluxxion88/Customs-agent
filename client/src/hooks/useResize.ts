import { useRef, useCallback, useEffect } from 'react';

interface UseResizeOptions {
  min: number;
  max: number;
  onResize: (size: number) => void;
  direction?: 'horizontal' | 'vertical';
}

export function useResize({ min, max, onResize, direction = 'horizontal' }: UseResizeOptions) {
  const dragging = useRef(false);
  const startPos = useRef(0);
  const startSize = useRef(0);

  const onMouseDown = useCallback((e: React.MouseEvent, currentSize: number) => {
    e.preventDefault();
    dragging.current = true;
    startPos.current = direction === 'horizontal' ? e.clientX : e.clientY;
    startSize.current = currentSize;

    const handleRef = e.currentTarget as HTMLElement;
    handleRef.classList.add('dragging');

    const onMove = (ev: MouseEvent) => {
      if (!dragging.current) return;
      const delta = direction === 'horizontal'
        ? ev.clientX - startPos.current
        : ev.clientY - startPos.current;
      const newSize = Math.max(min, Math.min(max, startSize.current + delta));
      onResize(newSize);
    };

    const onUp = () => {
      dragging.current = false;
      handleRef.classList.remove('dragging');
      document.removeEventListener('mousemove', onMove);
      document.removeEventListener('mouseup', onUp);
    };

    document.addEventListener('mousemove', onMove);
    document.addEventListener('mouseup', onUp);
  }, [min, max, onResize, direction]);

  return { onMouseDown };
}

type Ratios = { a: number; b: number; c: number };

// For vertical resize within right panel sections
export function useVerticalRatioResize(
  containerRef: React.RefObject<HTMLElement>,
  setRatios: (fn: (prev: Ratios) => Ratios) => void,
  which: 'ab' | 'bc'
) {
  const dragging = useRef(false);
  const startY = useRef(0);
  const startRatios = useRef({ a: 0, b: 0, c: 0 });

  const onMouseDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    dragging.current = true;
    startY.current = e.clientY;

    setRatios(prev => {
      startRatios.current = prev;
      return prev;
    });

    const onMove = (ev: MouseEvent) => {
      if (!dragging.current || !containerRef.current) return;
      const h = containerRef.current.getBoundingClientRect().height;
      if (h === 0) return;
      const delta = (ev.clientY - startY.current) / h;

      setRatios(() => {
        const { a, b, c } = startRatios.current;
        const MIN = 0.05;
        if (which === 'ab') {
          const newA = Math.max(MIN, Math.min(1 - MIN * 2, a + delta));
          const diff = newA - a;
          const newB = Math.max(MIN, b - diff);
          const total = newA + newB + c;
          return { a: newA / total, b: newB / total, c: c / total };
        } else {
          const newB = Math.max(MIN, Math.min(1 - MIN * 2, b + delta));
          const diff = newB - b;
          const newC = Math.max(MIN, c - diff);
          const total = a + newB + newC;
          return { a: a / total, b: newB / total, c: newC / total };
        }
      });
    };

    const onUp = () => {
      dragging.current = false;
      document.removeEventListener('mousemove', onMove);
      document.removeEventListener('mouseup', onUp);
    };

    document.addEventListener('mousemove', onMove);
    document.addEventListener('mouseup', onUp);
  }, [containerRef, setRatios, which]);

  return { onMouseDown };
}
