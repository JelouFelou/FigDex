import { useState } from 'react';
type Character = { name: string; character: string; total: number; cover_ids: string[] };

export function CharacterShelf({ characters, pl, onOpen }: { characters: Character[]; pl: boolean; onOpen: (character: string) => void }) {
  const [all, setAll] = useState(false);
  if (!characters.length) return null;
  return <section className="character-section"><div className="section-title"><h3>{pl ? 'Postacie' : 'Characters'}</h3>{characters.length > 6 && <button onClick={() => setAll(value => !value)}>{all ? (pl ? 'Pokaż mniej' : 'Show less') : (pl ? 'Zobacz wszystkie' : 'View all')} →</button>}</div>
    {characters.length ? <div className="character-shelf">{(all ? characters : characters.slice(0, 6)).map(character => <button key={character.character} onClick={() => onOpen(character.character)}>{character.cover_ids[0] && <img loading="lazy" src={`/api/v1/catalog/index/images/${character.cover_ids[0]}`} alt="" />}<strong>{character.name}</strong><span>{character.total} {pl ? 'wariantów' : 'variants'}</span></button>)}</div> : <p className="character-empty">{pl ? 'Nie ma jeszcze przypisanych postaci. Możesz przypisać postać w szczegółach figurki → Klasyfikacja.' : 'No characters have been assigned yet. Assign a character in figure details → Classification.'}</p>}
  </section>;
}
