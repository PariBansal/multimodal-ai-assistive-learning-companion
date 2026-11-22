-- Recovered LumenLearn schema baseline, reconstructed from the connected Supabase catalog.
-- Apply only to a clean Supabase project after reviewing the recovery README.
-- It is not intended to be replayed against the already-provisioned connected project.

CREATE TABLE public.profiles (
  id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  first_name text,
  last_name text,
  avatar_url text,
  role text NOT NULL DEFAULT 'student' CHECK (role IN ('student','teacher','admin')),
  updated_at timestamptz DEFAULT now()
);

CREATE TABLE public.learning_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('course','document','note','flashcard','quiz','session','conversation')),
  title text NOT NULL,
  detail text NOT NULL DEFAULT '',
  progress integer NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.courses (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  teacher_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  title text NOT NULL,
  description text NOT NULL DEFAULT '',
  published boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.documents (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  learning_item_id uuid REFERENCES public.learning_items(id) ON DELETE SET NULL,
  storage_path text NOT NULL UNIQUE,
  original_name text NOT NULL,
  mime_type text NOT NULL,
  size_bytes bigint NOT NULL CHECK (size_bytes >= 0),
  modality text NOT NULL CHECK (modality IN ('document','image','audio')),
  status text NOT NULL DEFAULT 'uploaded' CHECK (status IN ('uploaded','processing','ready','failed')),
  error_message text,
  extracted_text text,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.enrollments (
  course_id uuid NOT NULL REFERENCES public.courses(id) ON DELETE CASCADE,
  student_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  progress integer NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  enrolled_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (course_id, student_id)
);

CREATE TABLE public.course_topics (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  course_id uuid NOT NULL REFERENCES public.courses(id) ON DELETE CASCADE,
  title text NOT NULL,
  position integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.document_chunks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id uuid NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  chunk_index integer NOT NULL CHECK (chunk_index >= 0),
  content text NOT NULL,
  embedding jsonb,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (document_id, chunk_index)
);

CREATE TABLE public.conversations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  title text NOT NULL DEFAULT 'New learning conversation',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id uuid NOT NULL REFERENCES public.conversations(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN ('user','assistant')),
  content text NOT NULL,
  citations jsonb NOT NULL DEFAULT '[]'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.quiz_attempts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  learning_item_id uuid REFERENCES public.learning_items(id) ON DELETE SET NULL,
  topic text NOT NULL,
  score numeric(5,2) NOT NULL CHECK (score BETWEEN 0 AND 100),
  total_questions integer NOT NULL CHECK (total_questions > 0),
  answers jsonb NOT NULL DEFAULT '[]'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.study_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  event_type text NOT NULL CHECK (event_type IN ('study_session','topic_completed','feedback')),
  topic text,
  duration_minutes integer NOT NULL DEFAULT 0 CHECK (duration_minutes >= 0),
  outcome jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.processing_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  job_type text NOT NULL CHECK (job_type IN ('document_process','study_generate','text_to_speech')),
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  dedupe_key text NOT NULL,
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','processing','completed','failed')),
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  max_attempts integer NOT NULL DEFAULT 4 CHECK (max_attempts BETWEEN 1 AND 10),
  available_at timestamptz NOT NULL DEFAULT now(),
  locked_at timestamptz,
  result jsonb,
  error_message text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.assignments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  course_id uuid NOT NULL REFERENCES public.courses(id) ON DELETE CASCADE,
  teacher_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  title text NOT NULL,
  description text NOT NULL DEFAULT '',
  due_at timestamptz,
  points integer NOT NULL DEFAULT 100 CHECK (points BETWEEN 1 AND 10000),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.course_materials (
  course_id uuid NOT NULL REFERENCES public.courses(id) ON DELETE CASCADE,
  document_id uuid NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
  teacher_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (course_id, document_id)
);

CREATE TABLE public.submissions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  assignment_id uuid NOT NULL REFERENCES public.assignments(id) ON DELETE CASCADE,
  student_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  content text NOT NULL,
  status text NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted','graded')),
  score numeric(8,2) CHECK (score IS NULL OR score >= 0),
  feedback text,
  submitted_at timestamptz NOT NULL DEFAULT now(),
  graded_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (assignment_id, student_id)
);

CREATE INDEX learning_items_user_kind_idx ON public.learning_items(user_id, kind, updated_at DESC);
CREATE INDEX document_chunks_owner_idx ON public.document_chunks(user_id, document_id, chunk_index);
CREATE INDEX conversations_owner_idx ON public.conversations(user_id, updated_at DESC);
CREATE INDEX messages_conversation_idx ON public.messages(conversation_id, created_at);
CREATE INDEX courses_teacher_idx ON public.courses(teacher_id, updated_at DESC);
CREATE INDEX enrollments_student_idx ON public.enrollments(student_id, enrolled_at DESC);
CREATE INDEX quiz_attempts_user_created_idx ON public.quiz_attempts(user_id, created_at DESC);
CREATE INDEX study_events_user_created_idx ON public.study_events(user_id, created_at DESC);
CREATE UNIQUE INDEX processing_jobs_active_dedupe_idx ON public.processing_jobs(user_id, job_type, dedupe_key) WHERE status IN ('queued','processing');
CREATE INDEX processing_jobs_queue_idx ON public.processing_jobs(status, available_at, created_at);
CREATE INDEX processing_jobs_user_idx ON public.processing_jobs(user_id, created_at DESC);
CREATE INDEX assignments_course_due_idx ON public.assignments(course_id, due_at);
CREATE INDEX submissions_student_idx ON public.submissions(student_id, submitted_at DESC);

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.learning_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.courses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.enrollments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.course_topics ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.quiz_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.study_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.processing_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.course_materials ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.submissions ENABLE ROW LEVEL SECURITY;

CREATE POLICY profiles_select_policy ON public.profiles FOR SELECT TO authenticated USING (auth.uid() = id);
CREATE POLICY profiles_insert_policy ON public.profiles FOR INSERT TO authenticated WITH CHECK (auth.uid() = id AND role = 'student');
CREATE POLICY profiles_update_policy ON public.profiles FOR UPDATE TO authenticated USING (auth.uid() = id);
CREATE POLICY profiles_delete_policy ON public.profiles FOR DELETE TO authenticated USING (auth.uid() = id);
CREATE POLICY learning_items_select_policy ON public.learning_items FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY learning_items_insert_policy ON public.learning_items FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
CREATE POLICY learning_items_update_policy ON public.learning_items FOR UPDATE TO authenticated USING (auth.uid() = user_id);
CREATE POLICY learning_items_delete_policy ON public.learning_items FOR DELETE TO authenticated USING (auth.uid() = user_id);
CREATE POLICY documents_owner_select ON public.documents FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY documents_owner_insert ON public.documents FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id AND (learning_item_id IS NULL OR EXISTS (SELECT 1 FROM public.learning_items li WHERE li.id = learning_item_id AND li.user_id = auth.uid())));
CREATE POLICY documents_owner_update ON public.documents FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id AND (learning_item_id IS NULL OR EXISTS (SELECT 1 FROM public.learning_items li WHERE li.id = learning_item_id AND li.user_id = auth.uid())));
CREATE POLICY documents_owner_delete ON public.documents FOR DELETE TO authenticated USING (auth.uid() = user_id);
CREATE POLICY chunks_owner_all ON public.document_chunks FOR ALL TO authenticated USING (auth.uid() = user_id AND EXISTS (SELECT 1 FROM public.documents d WHERE d.id = document_id AND d.user_id = auth.uid())) WITH CHECK (auth.uid() = user_id AND EXISTS (SELECT 1 FROM public.documents d WHERE d.id = document_id AND d.user_id = auth.uid()));
CREATE POLICY conversations_owner_all ON public.conversations FOR ALL TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE POLICY messages_owner_all ON public.messages FOR ALL TO authenticated USING (auth.uid() = user_id AND EXISTS (SELECT 1 FROM public.conversations c WHERE c.id = conversation_id AND c.user_id = auth.uid())) WITH CHECK (auth.uid() = user_id AND EXISTS (SELECT 1 FROM public.conversations c WHERE c.id = conversation_id AND c.user_id = auth.uid()));
CREATE POLICY courses_read_access ON public.courses FOR SELECT TO authenticated USING (teacher_id = auth.uid() OR published);
CREATE POLICY courses_teacher_insert ON public.courses FOR INSERT TO authenticated WITH CHECK (teacher_id = auth.uid() AND EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role IN ('teacher','admin')));
CREATE POLICY courses_teacher_update ON public.courses FOR UPDATE TO authenticated USING ((teacher_id = auth.uid() AND EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role IN ('teacher','admin'))) OR EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'admin')) WITH CHECK ((teacher_id = auth.uid() AND EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role IN ('teacher','admin'))) OR EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'admin'));
CREATE POLICY courses_teacher_delete ON public.courses FOR DELETE TO authenticated USING ((teacher_id = auth.uid() AND EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role IN ('teacher','admin'))) OR EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'admin'));
CREATE POLICY enrollments_read_own_or_teacher ON public.enrollments FOR SELECT TO authenticated USING (student_id = auth.uid() OR EXISTS (SELECT 1 FROM public.courses c WHERE c.id = course_id AND c.teacher_id = auth.uid()) OR EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'admin'));
CREATE POLICY enrollments_student_insert ON public.enrollments FOR INSERT TO authenticated WITH CHECK (student_id = auth.uid() AND EXISTS (SELECT 1 FROM public.courses c WHERE c.id = course_id AND c.published));
CREATE POLICY enrollments_student_update ON public.enrollments FOR UPDATE TO authenticated USING (student_id = auth.uid() OR EXISTS (SELECT 1 FROM public.courses c WHERE c.id = course_id AND c.teacher_id = auth.uid()) OR EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'admin')) WITH CHECK (student_id = auth.uid() OR EXISTS (SELECT 1 FROM public.courses c WHERE c.id = course_id AND c.teacher_id = auth.uid()) OR EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'admin'));
CREATE POLICY enrollments_student_delete ON public.enrollments FOR DELETE TO authenticated USING (student_id = auth.uid() OR EXISTS (SELECT 1 FROM public.courses c WHERE c.id = course_id AND c.teacher_id = auth.uid()) OR EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'admin'));
CREATE POLICY course_topics_read ON public.course_topics FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.courses c WHERE c.id = course_id AND (c.published OR c.teacher_id = auth.uid())));
CREATE POLICY course_topics_teacher_insert ON public.course_topics FOR INSERT TO authenticated WITH CHECK (EXISTS (SELECT 1 FROM public.courses c JOIN public.profiles p ON p.id = auth.uid() WHERE c.id = course_id AND c.teacher_id = auth.uid() AND p.role IN ('teacher','admin')));
CREATE POLICY course_topics_teacher_update ON public.course_topics FOR UPDATE TO authenticated USING (EXISTS (SELECT 1 FROM public.courses c JOIN public.profiles p ON p.id = auth.uid() WHERE c.id = course_id AND ((c.teacher_id = auth.uid() AND p.role IN ('teacher','admin')) OR p.role = 'admin'))) WITH CHECK (EXISTS (SELECT 1 FROM public.courses c JOIN public.profiles p ON p.id = auth.uid() WHERE c.id = course_id AND ((c.teacher_id = auth.uid() AND p.role IN ('teacher','admin')) OR p.role = 'admin')));
CREATE POLICY course_topics_teacher_delete ON public.course_topics FOR DELETE TO authenticated USING (EXISTS (SELECT 1 FROM public.courses c JOIN public.profiles p ON p.id = auth.uid() WHERE c.id = course_id AND ((c.teacher_id = auth.uid() AND p.role IN ('teacher','admin')) OR p.role = 'admin')));
CREATE POLICY quiz_attempts_owner_select ON public.quiz_attempts FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY quiz_attempts_owner_insert ON public.quiz_attempts FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id AND (learning_item_id IS NULL OR EXISTS (SELECT 1 FROM public.learning_items li WHERE li.id = learning_item_id AND li.user_id = auth.uid())));
CREATE POLICY quiz_attempts_owner_update ON public.quiz_attempts FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id AND (learning_item_id IS NULL OR EXISTS (SELECT 1 FROM public.learning_items li WHERE li.id = learning_item_id AND li.user_id = auth.uid())));
CREATE POLICY quiz_attempts_owner_delete ON public.quiz_attempts FOR DELETE TO authenticated USING (auth.uid() = user_id);
CREATE POLICY study_events_owner_all ON public.study_events FOR ALL TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE POLICY processing_jobs_owner_select ON public.processing_jobs FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY assignments_select_enrolled_or_teacher ON public.assignments FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.courses c WHERE c.id = course_id AND (c.teacher_id = auth.uid() OR EXISTS (SELECT 1 FROM public.enrollments e WHERE e.course_id = assignments.course_id AND e.student_id = auth.uid()) OR EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'admin'))));
CREATE POLICY assignments_teacher_insert ON public.assignments FOR INSERT TO authenticated WITH CHECK (teacher_id = auth.uid() AND EXISTS (SELECT 1 FROM public.courses c JOIN public.profiles p ON p.id = auth.uid() WHERE c.id = course_id AND c.teacher_id = auth.uid() AND p.role IN ('teacher','admin')));
CREATE POLICY assignments_teacher_update ON public.assignments FOR UPDATE TO authenticated USING (teacher_id = auth.uid() AND EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role IN ('teacher','admin'))) WITH CHECK (teacher_id = auth.uid() AND EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role IN ('teacher','admin')));
CREATE POLICY assignments_teacher_delete ON public.assignments FOR DELETE TO authenticated USING (teacher_id = auth.uid() AND EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role IN ('teacher','admin')));
CREATE POLICY course_materials_read ON public.course_materials FOR SELECT TO authenticated USING (EXISTS (SELECT 1 FROM public.courses c WHERE c.id = course_id AND (c.teacher_id = auth.uid() OR EXISTS (SELECT 1 FROM public.enrollments e WHERE e.course_id = course_materials.course_id AND e.student_id = auth.uid()) OR EXISTS (SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'admin'))));
CREATE POLICY course_materials_teacher_insert ON public.course_materials FOR INSERT TO authenticated WITH CHECK (teacher_id = auth.uid() AND EXISTS (SELECT 1 FROM public.courses c JOIN public.profiles p ON p.id = auth.uid() WHERE c.id = course_id AND c.teacher_id = auth.uid() AND p.role IN ('teacher','admin')) AND EXISTS (SELECT 1 FROM public.documents d WHERE d.id = document_id AND d.user_id = auth.uid()));
CREATE POLICY course_materials_teacher_delete ON public.course_materials FOR DELETE TO authenticated USING (teacher_id = auth.uid() AND EXISTS (SELECT 1 FROM public.courses c JOIN public.profiles p ON p.id = auth.uid() WHERE c.id = course_id AND c.teacher_id = auth.uid() AND p.role IN ('teacher','admin')));
CREATE POLICY submissions_select_student_or_teacher ON public.submissions FOR SELECT TO authenticated USING (student_id = auth.uid() OR EXISTS (SELECT 1 FROM public.assignments a JOIN public.courses c ON c.id = a.course_id WHERE a.id = assignment_id AND c.teacher_id = auth.uid()));
CREATE POLICY submissions_student_insert ON public.submissions FOR INSERT TO authenticated WITH CHECK (student_id = auth.uid() AND EXISTS (SELECT 1 FROM public.assignments a JOIN public.enrollments e ON e.course_id = a.course_id WHERE a.id = assignment_id AND e.student_id = auth.uid()));
CREATE POLICY submissions_teacher_update ON public.submissions FOR UPDATE TO authenticated USING (EXISTS (SELECT 1 FROM public.assignments a JOIN public.courses c ON c.id = a.course_id JOIN public.profiles p ON p.id = auth.uid() WHERE a.id = assignment_id AND c.teacher_id = auth.uid() AND p.role IN ('teacher','admin'))) WITH CHECK (EXISTS (SELECT 1 FROM public.assignments a JOIN public.courses c ON c.id = a.course_id JOIN public.profiles p ON p.id = auth.uid() WHERE a.id = assignment_id AND c.teacher_id = auth.uid() AND p.role IN ('teacher','admin')));

GRANT SELECT, INSERT, UPDATE, DELETE ON public.learning_items, public.documents TO authenticated;
GRANT SELECT, UPDATE ON public.profiles TO authenticated;
GRANT SELECT ON public.processing_jobs TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.profiles, public.learning_items, public.documents, public.document_chunks, public.conversations, public.messages, public.courses, public.enrollments, public.course_topics, public.quiz_attempts, public.study_events, public.processing_jobs, public.assignments, public.course_materials, public.submissions TO service_role;

CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  INSERT INTO public.profiles (id, first_name)
  VALUES (NEW.id, NEW.raw_user_meta_data ->> 'first_name');
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.prevent_self_role_change()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
  IF auth.uid() IS NOT NULL AND NEW.role IS DISTINCT FROM OLD.role THEN
    RAISE EXCEPTION 'Role changes require administrator approval';
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER protect_profile_role BEFORE UPDATE ON public.profiles FOR EACH ROW EXECUTE FUNCTION public.prevent_self_role_change();
CREATE TRIGGER on_auth_user_created AFTER INSERT ON auth.users FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

CREATE OR REPLACE FUNCTION public.enqueue_processing_job(p_user_id uuid, p_job_type text, p_payload jsonb, p_dedupe_key text)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE job_id uuid;
BEGIN
  INSERT INTO public.processing_jobs(user_id, job_type, payload, dedupe_key)
  VALUES (p_user_id, p_job_type, p_payload, p_dedupe_key)
  ON CONFLICT (user_id, job_type, dedupe_key) WHERE status IN ('queued','processing')
  DO UPDATE SET updated_at = now()
  RETURNING id INTO job_id;
  RETURN job_id;
END;
$$;

CREATE OR REPLACE FUNCTION public.claim_processing_job(p_lease_seconds integer DEFAULT 1200)
RETURNS SETOF public.processing_jobs LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE selected_id uuid;
BEGIN
  UPDATE public.processing_jobs SET status='failed', locked_at=NULL,
    error_message=COALESCE(error_message,'Worker lease expired after the final attempt.'), updated_at=now()
  WHERE status='processing' AND locked_at < now() - make_interval(secs => p_lease_seconds) AND attempts >= max_attempts;
  SELECT id INTO selected_id FROM public.processing_jobs
  WHERE attempts < max_attempts AND ((status='queued' AND available_at <= now()) OR (status='processing' AND locked_at < now() - make_interval(secs => p_lease_seconds)))
  ORDER BY available_at, created_at FOR UPDATE SKIP LOCKED LIMIT 1;
  IF selected_id IS NULL THEN RETURN; END IF;
  RETURN QUERY UPDATE public.processing_jobs SET status='processing', attempts=attempts+1, locked_at=now(), updated_at=now()
  WHERE id=selected_id RETURNING *;
END;
$$;
REVOKE ALL ON FUNCTION public.enqueue_processing_job(uuid,text,jsonb,text) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.claim_processing_job(integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.enqueue_processing_job(uuid,text,jsonb,text) TO service_role;
GRANT EXECUTE ON FUNCTION public.claim_processing_job(integer) TO service_role;

INSERT INTO storage.buckets(id, name, public, file_size_limit, allowed_mime_types)
VALUES ('learning-materials','learning-materials',false,20971520,ARRAY['application/pdf','text/plain','application/vnd.openxmlformats-officedocument.wordprocessingml.document','image/png','image/jpeg','audio/mpeg','audio/wav'])
ON CONFLICT (id) DO NOTHING;
CREATE POLICY learning_materials_select ON storage.objects FOR SELECT TO authenticated USING (bucket_id='learning-materials' AND (storage.foldername(name))[1]=auth.uid()::text);
CREATE POLICY learning_materials_insert ON storage.objects FOR INSERT TO authenticated WITH CHECK (bucket_id='learning-materials' AND (storage.foldername(name))[1]=auth.uid()::text);
CREATE POLICY learning_materials_delete ON storage.objects FOR DELETE TO authenticated USING (bucket_id='learning-materials' AND (storage.foldername(name))[1]=auth.uid()::text);
