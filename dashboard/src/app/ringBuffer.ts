export interface RingBufferEntry {
  timestamp: number;
  value: number;
}

export class RingBuffer {
  private buffer: RingBufferEntry[] = [];
  private maxSize: number;

  constructor(maxSize: number) {
    this.maxSize = maxSize;
  }

  add(entry: RingBufferEntry): void {
    this.buffer.push(entry);
    if (this.buffer.length > this.maxSize) {
      this.buffer.shift();
    }
  }

  getAll(): RingBufferEntry[] {
    return [...this.buffer];
  }

  clear(): void {
    this.buffer = [];
  }

  size(): number {
    return this.buffer.length;
  }

  last(): RingBufferEntry | undefined {
    return this.buffer[this.buffer.length - 1];
  }
}

export default RingBuffer;
