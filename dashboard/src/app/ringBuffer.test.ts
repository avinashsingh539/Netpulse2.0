import { describe, it, expect } from 'vitest';
import RingBuffer from './ringBuffer';

describe('RingBuffer', () => {
  it('should have maximum capacity', () => {
    const buffer = new RingBuffer(3);
    expect(buffer.size()).toBe(0);

    buffer.add({ timestamp: 1, value: 10 });
    expect(buffer.size()).toBe(1);

    buffer.add({ timestamp: 2, value: 20 });
    expect(buffer.size()).toBe(2);

    buffer.add({ timestamp: 3, value: 30 });
    expect(buffer.size()).toBe(3);

    // Buffer should not exceed max size
    buffer.add({ timestamp: 4, value: 40 });
    expect(buffer.size()).toBe(3);
  });

  it('should maintain FIFO order when full', () => {
    const buffer = new RingBuffer(2);
    buffer.add({ timestamp: 1, value: 10 });
    buffer.add({ timestamp: 2, value: 20 });
    buffer.add({ timestamp: 3, value: 30 });

    const entries = buffer.getAll();
    expect(entries).toHaveLength(2);
    expect(entries[0].timestamp).toBe(2);
    expect(entries[1].timestamp).toBe(3);
  });

  it('should handle duplicate timestamps', () => {
    const buffer = new RingBuffer(3);
    buffer.add({ timestamp: 1, value: 10 });
    buffer.add({ timestamp: 1, value: 20 }); // same timestamp, different value
    buffer.add({ timestamp: 2, value: 30 });

    expect(buffer.size()).toBe(3);
    expect(buffer.getAll()[0].value).toBe(10);
    expect(buffer.getAll()[1].value).toBe(20);
    expect(buffer.getAll()[2].value).toBe(30);
  });

  it('should be independent per instance', () => {
    const buffer1 = new RingBuffer(2);
    const buffer2 = new RingBuffer(3);

    buffer1.add({ timestamp: 1, value: 10 });
    buffer1.add({ timestamp: 2, value: 20 });

    buffer2.add({ timestamp: 1, value: 100 });
    buffer2.add({ timestamp: 2, value: 200 });
    buffer2.add({ timestamp: 3, value: 300 });

    expect(buffer1.size()).toBe(2);
    expect(buffer2.size()).toBe(3);
  });

  it('should return last entry', () => {
    const buffer = new RingBuffer(3);
    expect(buffer.last()).toBeUndefined();

    buffer.add({ timestamp: 1, value: 10 });
    expect(buffer.last()).toEqual({ timestamp: 1, value: 10 });

    buffer.add({ timestamp: 2, value: 20 });
    expect(buffer.last()).toEqual({ timestamp: 2, value: 20 });
  });

  it('should clear the buffer', () => {
    const buffer = new RingBuffer(5);
    buffer.add({ timestamp: 1, value: 10 });
    buffer.add({ timestamp: 2, value: 20 });

    buffer.clear();
    expect(buffer.size()).toBe(0);
    expect(buffer.last()).toBeUndefined();
  });

  it('should handle getAll returning a copy', () => {
    const buffer = new RingBuffer(2);
    buffer.add({ timestamp: 1, value: 10 });
    buffer.add({ timestamp: 2, value: 20 });

    const entries1 = buffer.getAll();

    // Modifying the returned array should not affect the buffer
    entries1.push({ timestamp: 3, value: 30 });
    expect(buffer.size()).toBe(2);
    expect(buffer.getAll().length).toBe(2);
  });
});