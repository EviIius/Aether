import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { SettingGroup, SwitchRow } from "./rows";
import { api } from "@/lib/api";
import {
  environment,
  pushSupport,
  thisDevice,
  turnOff,
  turnOn,
  type PushDevice,
  type PushEnvironment,
  type PushState,
} from "@/lib/push";

const HELP: Record<string, string> = {
  "install-first":
    "On iPhone and iPad, notifications only work in the Home Screen app. In Safari, tap Share, then Add to Home Screen. Open Aether from the Home Screen and come back here.",
  insecure:
    "Open Aether at its https:// address (your Tailscale link) to turn notifications on.",
  unsupported: "This browser can't receive web notifications.",
};

function when(iso: string | null | undefined) {
  if (!iso) return "";
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? ""
    : date.toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      });
}

export function DeviceRow({
  device,
  current,
  onTest,
  onRemove,
}: {
  device: PushDevice;
  current: boolean;
  onTest: () => void;
  onRemove: () => void;
}) {
  return (
    <li className="flex flex-wrap items-center gap-2 rounded-lg border border-line p-3">
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium">
          {device.label}
          {current && (
            <span className="font-normal text-fg-3"> · this one</span>
          )}
        </p>
        <p className="text-xs text-fg-3">
          {device.service}
          {device.last_error
            ? ` · Last try failed: ${device.last_error}`
            : device.last_sent_at
              ? ` · Last sent ${when(device.last_sent_at)}`
              : ` · Added ${when(device.created_at)}`}
        </p>
      </div>
      <Button
        variant="outline"
        aria-label={`Send a test to ${device.label}`}
        onClick={onTest}
      >
        Test
      </Button>
      <Button
        variant="ghost"
        aria-label={`Remove ${device.label}`}
        onClick={onRemove}
      >
        Remove
      </Button>
    </li>
  );
}

export function NotificationsPane({
  answers,
  onAnswersChange,
  routines = true,
  onRoutinesChange = () => {},
  notes = true,
  onNotesChange = () => {},
  badge = true,
  onBadgeChange = () => {},
  env,
  preview,
}: {
  answers: boolean;
  onAnswersChange: (value: boolean) => void;
  routines?: boolean;
  onRoutinesChange?: (value: boolean) => void;
  notes?: boolean;
  onNotesChange?: (value: boolean) => void;
  badge?: boolean;
  onBadgeChange?: (value: boolean) => void;
  env?: PushEnvironment;
  preview?: PushState;
}) {
  const query = useQueryClient();
  const state = useQuery({
    queryKey: ["push"],
    queryFn: () => api<PushState>("/push"),
    enabled: !preview,
  });
  const data = preview ?? state.data;
  const support = pushSupport(env ?? environment());
  const [busy, setBusy] = useState(false);
  const mine = thisDevice();
  const subscribed = !!mine && !!data?.devices.some((d) => d.id === mine);
  const refresh = () => query.invalidateQueries({ queryKey: ["push"] });
  const act = async (work: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    try {
      await work();
      if (done) toast(done);
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Something went wrong. Try again.",
      );
    } finally {
      setBusy(false);
      void refresh();
    }
  };
  const test = (device?: string) =>
    act(async () => {
      const result = await api<{ sent: number; failed: string[] }>(
        "/push/test",
        device ? { device_id: device } : {},
      );
      if (result.failed.length) throw new Error(result.failed.join(" · "));
      if (!result.sent) throw new Error("No device is set up yet.");
    }, "Test sent");
  return (
    <>
      <p className="set-intro">
        Get a notification on your phone when a long answer is ready. It's
        encrypted for your device: Apple's or Google's push service delivers it
        but can't read it.
      </p>
      {support === "ready" ? (
        <div className="flex flex-wrap gap-2">
          {subscribed ? (
            <Button
              variant="outline"
              disabled={busy}
              onClick={() =>
                void act(turnOff, "Notifications are off on this device")
              }
            >
              Turn off on this device
            </Button>
          ) : (
            <Button
              disabled={busy || !data}
              onClick={() =>
                data &&
                void act(
                  () => turnOn(data.public_key),
                  "Notifications are on for this device",
                )
              }
            >
              Turn on for this device
            </Button>
          )}
        </div>
      ) : (
        <p className="rounded-lg border border-line bg-surface-2 p-3 text-sm text-fg-2">
          {HELP[support]}
        </p>
      )}
      <section className="space-y-3" aria-labelledby="notification-devices">
        <h3 id="notification-devices" className="font-medium">
          Devices
        </h3>
        {data?.devices.length ? (
          <ul className="space-y-2">
            {data.devices.map((device) => (
              <DeviceRow
                key={device.id}
                device={device}
                current={device.id === mine}
                onTest={() => void test(device.id)}
                onRemove={() =>
                  void act(
                    () =>
                      device.id === mine
                        ? turnOff()
                        : api(
                            `/push/devices/${device.id}`,
                            undefined,
                            "DELETE",
                          ),
                    `${device.label} removed`,
                  )
                }
              />
            ))}
          </ul>
        ) : (
          <p className="text-sm text-fg-3">No devices yet.</p>
        )}
      </section>
      <SettingGroup title="Notify me when">
        <SwitchRow
          title={"An answer takes longer than 20 seconds"}
          hint={"Not while Aether is on that device's screen."}
          checked={answers}
          onChange={onAnswersChange}
        />
        <SwitchRow
          title={"A scheduled task is done, or a watch has news"}
          hint={
            "With the start of what it says, so a morning brief reads from the lock screen."
          }
          checked={routines}
          onChange={onRoutinesChange}
        />
        <SwitchRow
          title={"Meeting notes are ready"}
          hint={"When Aether has written notes from a new recording."}
          checked={notes}
          onChange={onNotesChange}
        />
      </SettingGroup>
      <SettingGroup title="On the app icon">
        <SwitchRow
          title={"Count what's waiting for you"}
          hint={
            "What a watch told you, memory suggestions, form values to review and new meeting notes, on Aether's Home Screen icon."
          }
          checked={badge}
          onChange={onBadgeChange}
        />
      </SettingGroup>
    </>
  );
}
