import MediaSelector from './MediaSelector';

export default function AdditionalPhotosEditor({ value, onChange }) {
  const updatePhoto = (index, photo) => {
    const next = [...value];
    next[index] = photo;
    onChange(next.filter(Boolean));
  };

  return (
    <fieldset className="grid gap-4 rounded-lg border p-4 sm:grid-cols-2">
      <legend className="px-1 text-sm font-medium">Дополнительные фотографии</legend>
      {Array.from({ length: value.length ? 2 : 1 }, (_, index) => {
        const label = `Фотография ${index + 2}`;
        return (
          <div key={index} role="group" aria-label={label}>
            <MediaSelector value={value[index]} onChange={photo => updatePhoto(index, photo)} label={label} />
          </div>
        );
      })}
    </fieldset>
  );
}
