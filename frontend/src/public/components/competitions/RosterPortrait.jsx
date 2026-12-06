import { isPlaceholderMedia, mediaUrl } from '@/utils/media';

export function rosterPortraitUrl(member) {
  for (const candidate of [member.person?.photo, member.photo]) {
    const photo = mediaUrl(candidate);
    if (photo && !isPlaceholderMedia(photo)) return photo;
  }
  return null;
}

export function hideBrokenRosterPortrait({ target }) {
  if (target.classList?.contains('hp-team-member-photo')) target.hidden = true;
}

export default function RosterPortrait({ member }) {
  const photo = rosterPortraitUrl(member);
  return <span className="hp-team-member-marker" aria-hidden="true">
    {photo && <img key={photo} className="hp-team-member-photo" src={photo} alt="" width={36} height={36}
      loading="lazy" onError={hideBrokenRosterPortrait} />}
  </span>;
}
