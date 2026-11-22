-- Security repair for projects with the pre-recovery policies.
-- This changes only policy expressions; it does not alter or delete application rows.
-- The DROP/CREATE pairs run transactionally as part of a migration.

DROP POLICY IF EXISTS "assignments_select_enrolled_or_teacher" ON public.assignments;
CREATE POLICY "assignments_select_enrolled_or_teacher" ON public.assignments
FOR SELECT TO authenticated
USING (
  EXISTS (
    SELECT 1 FROM public.courses c
    WHERE c.id = assignments.course_id
      AND (
        c.teacher_id = auth.uid()
        OR EXISTS (
          SELECT 1 FROM public.enrollments e
          WHERE e.course_id = assignments.course_id
            AND e.student_id = auth.uid()
        )
        OR EXISTS (
          SELECT 1 FROM public.profiles p
          WHERE p.id = auth.uid() AND p.role = 'admin'
        )
      )
  )
);

DROP POLICY IF EXISTS "course_materials_read" ON public.course_materials;
CREATE POLICY "course_materials_read" ON public.course_materials
FOR SELECT TO authenticated
USING (
  EXISTS (
    SELECT 1 FROM public.courses c
    WHERE c.id = course_materials.course_id
      AND (
        c.teacher_id = auth.uid()
        OR EXISTS (
          SELECT 1 FROM public.enrollments e
          WHERE e.course_id = course_materials.course_id
            AND e.student_id = auth.uid()
        )
        OR EXISTS (
          SELECT 1 FROM public.profiles p
          WHERE p.id = auth.uid() AND p.role = 'admin'
        )
      )
  )
);

DROP POLICY IF EXISTS "profiles_insert_policy" ON public.profiles;
CREATE POLICY "profiles_insert_policy" ON public.profiles
FOR INSERT TO authenticated
WITH CHECK (auth.uid() = id AND role = 'student');
