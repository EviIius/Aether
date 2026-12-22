import {
  degrees,
  hourLabel,
  isNight,
  skyLine,
  type BriefWeather,
} from "@/lib/brief";
import { SkyIcon } from "./SkyIcon";

/** The place the weather is being looked up for, or that it couldn't be. */
export function WeatherStep({
  place,
  failed,
}: {
  place: string;
  failed: boolean;
}) {
  return (
    <div className="weather" data-waiting={failed ? "failed" : "looking"}>
      <div className="weather-now">
        <SkyIcon sky="cloud" />
        <p>
          <span>
            {failed ? "No weather this time" : "Checking the weather"}
          </span>
          <small>{place}</small>
        </p>
      </div>
    </div>
  );
}

/** The weather a brief opens with, in the service's own numbers: now and what changes, then
 * the next hours. */
export function Weather({
  weather,
  at,
}: {
  weather: BriefWeather;
  /** When it was read, for a moon instead of a sun. */
  at?: Date;
}) {
  const { fahrenheit, high, low, feels, hours = [] } = weather;
  const temp = (celsius: number) => degrees(celsius, fahrenheit);
  const first = hours[0]?.at;
  const night = first
    ? // The hour before the first one listed is about now, on the place's own clock.
      isNight(new Date(new Date(first).getTime() - 60 * 60 * 1000))
    : at
      ? isNight(at)
      : false;
  const chill = feels != null && Math.abs(feels - weather.now) >= 3;
  const facts = [
    high != null && low != null && `H ${temp(high)} L ${temp(low)}`,
    chill && `Feels ${temp(feels)}`,
    // Last, as what a narrow phone may cut.
    weather.place,
  ].filter(Boolean);
  return (
    <div className="weather" role="group" aria-label="Weather">
      <div className="weather-now">
        <SkyIcon sky={weather.sky ?? "cloud"} night={night} />
        <strong>{temp(weather.now)}</strong>
        <p>
          <span>{skyLine(weather)}</span>
          <small>{facts.join(" · ")}</small>
        </p>
      </div>
      {hours.length > 1 && (
        <ol className="weather-hours" aria-label="Later">
          {hours.map((hour) => (
            <li key={hour.at}>
              <span>{hourLabel(hour.at)}</span>
              <SkyIcon sky={hour.sky} night={isNight(hour.at)} />
              <b>{temp(hour.celsius)}</b>
              <span className="sr-only">{hour.sky}</span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
