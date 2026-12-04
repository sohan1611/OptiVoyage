import type { ItemForecast } from '@/api/types';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';

export function EventsTable({ events }: { events: ItemForecast['events'] }) {
  if (!events.length) return null;
  return (
    <div className="mt-4">
      <Table aria-label="Forecast events">
        <TableHeader>
          <TableRow>
            <TableHead scope="col">Event</TableHead>
            <TableHead scope="col">Start date</TableHead>
            <TableHead scope="col">End date</TableHead>
            <TableHead scope="col">Source</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {events.map((event, index) => (
            <TableRow key={event.name + event.start_date + index}>
              <TableHead scope="row">{event.name}</TableHead>
              <TableCell>
                <time dateTime={event.start_date}>{event.start_date}</time>
              </TableCell>
              <TableCell>
                <time dateTime={event.end_date}>{event.end_date}</time>
              </TableCell>
              <TableCell>{event.source}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
