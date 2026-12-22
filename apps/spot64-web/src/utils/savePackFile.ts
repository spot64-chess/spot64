import { LessonPacksApi } from '../api/lessonPacks';
import { saveFile } from './saveFile';

/** Save the kept file byte for byte, under its pack id. */
export async function savePackFile(id: string) {
  saveFile(`${id}.json`, await LessonPacksApi.file(id));
}
