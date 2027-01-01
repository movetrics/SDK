// Web Bluetooth transport for the wireless link. The phone talks to the ESP32-S3 bridge
// (esp32-bridge/MovetricsBridge), which relays the bytes to the controller's UART4.
// The UUIDs and the device name are in the firmware:22-29.
//
// The bridge relays bytes only while one phone is subscribed to the TX characteristic,
// and it drops any command that arrives before that ("Enable return notifications before
// sending any command", MovetricsBridge.ino:116). open() therefore subscribes before it returns.
// Writes use writeValueWithResponse only, because the bridge's RX characteristic has the WRITE
// property alone (MovetricsBridge.ino:224-226).
// The browser side is not yet measured (docs/02-transports.md, U1).

import { AsyncQueue, type Transport } from './transport.ts';

// Bridge 1.4.1.3 and later advertises this and four digits of its own ("Movetrics-BLE 82F5"): filter with
// { namePrefix: BLE_DEVICE_NAME } or by BLE_SERVICE_UUID, never with { name: BLE_DEVICE_NAME }.
export const BLE_DEVICE_NAME = 'Movetrics-BLE'; // BridgeConfig.h
export const BLE_SERVICE_UUID = '6e400001-b5a3-f393-e0a9-e50e24dcca9e'; // BridgeConfig.h:25
export const BLE_RX_UUID = '6e400002-b5a3-f393-e0a9-e50e24dcca9e'; // BridgeConfig.h:26, phone to bridge
export const BLE_TX_UUID = '6e400003-b5a3-f393-e0a9-e50e24dcca9e'; // BridgeConfig.h:27, bridge to phone
// Read-only text diagnostics (key=value). Not part of the FDT protocol (BridgeConfig.h:28-29).
export const BLE_STATUS_UUID = '52e528e4-f391-4f88-a43a-3d911f82e040';

// The part of a BluetoothRemoteGATTCharacteristic that the transport uses for TX. After
// a 'characteristicvaluechanged' event the new value is in `value`, so the listener takes no argument.
export interface BleNotifyCharacteristic {
  readonly value?: DataView | null | undefined;
  startNotifications(): Promise<unknown>;
  stopNotifications(): Promise<unknown>;
  addEventListener(type: 'characteristicvaluechanged', listener: () => void): void;
  removeEventListener(type: 'characteristicvaluechanged', listener: () => void): void;
}

export interface BleWriteCharacteristic {
  writeValueWithResponse(value: Uint8Array): Promise<void>;
}

export interface BleCharacteristics {
  readonly notify: BleNotifyCharacteristic; // the TX characteristic (bridge to phone)
  readonly write: BleWriteCharacteristic; // the RX characteristic (phone to bridge)
}

function copyOf(view: DataView): Uint8Array {
  return Uint8Array.from(new Uint8Array(view.buffer, view.byteOffset, view.byteLength));
}

export class WebBluetoothTransport implements Transport {
  readonly #notify: BleNotifyCharacteristic;
  readonly #write: BleWriteCharacteristic;
  readonly #input = new AsyncQueue<Uint8Array>();
  readonly #onValue = (): void => {
    const value = this.#notify.value;
    if (value) this.#input.push(copyOf(value));
  };
  #tail: Promise<void> = Promise.resolve();
  #closed = false;

  readonly chunks: AsyncIterable<Uint8Array> = this.#input;

  private constructor(notify: BleNotifyCharacteristic, write: BleWriteCharacteristic) {
    this.#notify = notify;
    this.#write = write;
  }

  // Subscribes to TX and returns the transport. The listener is attached first, so no
  // notification is missed. If the subscription fails, the listener is removed and the error is raised.
  static async open(characteristics: BleCharacteristics): Promise<WebBluetoothTransport> {
    const transport = new WebBluetoothTransport(characteristics.notify, characteristics.write);
    characteristics.notify.addEventListener('characteristicvaluechanged', transport.#onValue);
    try {
      await characteristics.notify.startNotifications();
    } catch (error) {
      characteristics.notify.removeEventListener('characteristicvaluechanged', transport.#onValue);
      transport.#input.close();
      throw error;
    }
    return transport;
  }

  // Writes are queued one at a time, because the link allows one ATT write at a time.
  write(data: Uint8Array): Promise<void> {
    const bytes = data.slice();
    const sent = this.#tail.then(() => {
      if (this.#closed) throw new Error('the Bluetooth link is closed');
      return this.#write.writeValueWithResponse(bytes);
    });
    this.#tail = sent.then(
      () => undefined,
      () => undefined,
    );
    return sent;
  }

  async close(): Promise<void> {
    if (this.#closed) return;
    this.#closed = true;
    this.#notify.removeEventListener('characteristicvaluechanged', this.#onValue);
    this.#input.close();
    try {
      await this.#notify.stopNotifications();
    } catch {
      // The device may already be gone. The link is closed either way.
    }
  }
}
